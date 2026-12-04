// Package engine menjaga satu proses Python tetap hidup dengan model yang sudah
// dimuat, lalu mengirim foto kepadanya lewat stdin/stdout (satu JSON per baris).
// Tidak ada port yang dibuka: proses Python hanya bisa dijangkau dari sini.
package engine

import (
	"bufio"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"log/slog"
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
	"sync"
	"sync/atomic"
	"time"
)

var (
	ErrBusy    = errors.New("antrean mesin pembaca penuh")
	ErrTimeout = errors.New("mesin pembaca melewati batas waktu")
	ErrDown    = errors.New("mesin pembaca sedang tidak tersedia")
)

// DomainError berarti foto berhasil diproses tetapi hasilnya tidak bisa dipakai,
// misalnya tidak ada plat di dalamnya.
type DomainError struct {
	Code    string
	Message string
}

func (e *DomainError) Error() string { return e.Message }

type Config struct {
	PythonBin string
	Script    string
	Threads   int
	MaxQueue  int           // foto yang boleh menunggu selain yang sedang diproses
	Timeout   time.Duration // batas waktu satu foto di dalam mesin
	StartWait time.Duration // batas menunggu model selesai dimuat
}

type State string

const (
	StateLoading State = "loading"
	StateReady   State = "ready"
	StateDown    State = "down"
)

// Status adalah ringkasan untuk halaman web dan pemantauan.
type Status struct {
	State     State             `json:"state"`
	Queue     int               `json:"queue"`
	Processed int64             `json:"processed"`
	AverageMs int64             `json:"average_ms"`
	LoadMs    int64             `json:"load_ms,omitempty"`
	Models    map[string]string `json:"models,omitempty"`
}

type Engine struct {
	cfg Config
	log *slog.Logger

	turn      chan struct{} // kapasitas 1: CPU server hanya cukup untuk satu foto sekaligus
	queued    atomic.Int64
	processed atomic.Int64
	nextID    atomic.Int64

	mu      sync.Mutex
	proc    *process
	state   State
	changed chan struct{} // ditutup setiap kali state berubah
	ready   message
	avgMs   float64
}

type process struct {
	stdin   io.WriteCloser
	replies chan message
	done    chan struct{}
	kill    func()
}

type message struct {
	Event   string            `json:"event"`
	ID      string            `json:"id"`
	OK      bool              `json:"ok"`
	Code    string            `json:"code"`
	Message string            `json:"message"`
	Result  *Result           `json:"result"`
	Models  map[string]string `json:"models"`
	LoadMs  int64             `json:"load_ms"`
}

func New(cfg Config, log *slog.Logger) *Engine {
	if cfg.Timeout <= 0 {
		cfg.Timeout = 45 * time.Second
	}
	if cfg.StartWait <= 0 {
		cfg.StartWait = 60 * time.Second
	}
	if cfg.Threads <= 0 {
		cfg.Threads = 2
	}
	return &Engine{cfg: cfg, log: log, turn: make(chan struct{}, 1), state: StateLoading, changed: make(chan struct{})}
}

// Run menjalankan proses Python dan menghidupkannya lagi kalau mati, sampai ctx selesai.
func (e *Engine) Run(ctx context.Context) {
	wait := time.Second
	for ctx.Err() == nil {
		started := time.Now()
		err := e.runOnce(ctx)
		if ctx.Err() != nil {
			return
		}
		if time.Since(started) > time.Minute {
			wait = time.Second
		}
		e.log.Error("mesin pembaca berhenti", "error", fmt.Sprint(err), "coba_lagi", wait.String())
		select {
		case <-ctx.Done():
			return
		case <-time.After(wait):
		}
		wait = min(wait*2, 30*time.Second)
	}
}

func (e *Engine) runOnce(ctx context.Context) error {
	e.set(StateLoading, nil, message{})
	ctx, cancel := context.WithCancel(ctx)
	defer cancel()

	cmd := exec.CommandContext(ctx, e.cfg.PythonBin, "-u", e.cfg.Script)
	cmd.Dir = filepath.Dir(e.cfg.Script)
	cmd.Env = append(os.Environ(), "PYTHONUNBUFFERED=1", "ENGINE_THREADS="+strconv.Itoa(e.cfg.Threads))
	cmd.WaitDelay = 3 * time.Second
	stdin, err := cmd.StdinPipe()
	if err != nil {
		return err
	}
	stdout, err := cmd.StdoutPipe()
	if err != nil {
		return err
	}
	stderr, err := cmd.StderrPipe()
	if err != nil {
		return err
	}
	if err := cmd.Start(); err != nil {
		e.set(StateDown, nil, message{})
		return err
	}

	p := &process{stdin: stdin, replies: make(chan message, 8), done: make(chan struct{}), kill: cancel}
	var streams sync.WaitGroup
	streams.Add(2)
	go func() {
		defer streams.Done()
		lines := bufio.NewScanner(stderr)
		for lines.Scan() {
			e.log.Warn("mesin pembaca", "stderr", lines.Text())
		}
	}()
	go func() {
		defer streams.Done()
		e.readReplies(stdout, p)
	}()

	streams.Wait()
	err = cmd.Wait()
	e.set(StateDown, nil, message{}) // sebelum done, supaya permintaan berikutnya tidak memakai proses ini
	close(p.done)
	if err == nil {
		err = errors.New("proses Python selesai sendiri")
	}
	return err
}

func (e *Engine) readReplies(r io.Reader, p *process) {
	in := bufio.NewReaderSize(r, 1<<16)
	for {
		line, err := in.ReadBytes('\n')
		if len(line) > 1 {
			var m message
			if jsonErr := json.Unmarshal(line, &m); jsonErr != nil {
				e.log.Error("keluaran mesin pembaca tidak valid", "error", jsonErr.Error())
			} else if m.Event == "ready" {
				e.set(StateReady, p, m)
				e.log.Info("mesin pembaca siap", "load_ms", m.LoadMs)
			} else {
				select {
				case p.replies <- m:
				default: // tidak ada yang menunggu: balasan untuk permintaan yang sudah dibatalkan
				}
			}
		}
		if err != nil {
			return
		}
	}
}

func (e *Engine) set(s State, p *process, ready message) {
	e.mu.Lock()
	defer e.mu.Unlock()
	e.state, e.proc = s, p
	if s == StateReady {
		e.ready = ready
	}
	close(e.changed)
	e.changed = make(chan struct{})
}

// discard melupakan proses yang akan dimatikan, tanpa menunggu ia benar-benar berhenti.
func (e *Engine) discard(p *process) {
	e.mu.Lock()
	if e.proc == p {
		e.proc, e.state = nil, StateDown
	}
	e.mu.Unlock()
	p.kill()
}

// waitReady menunggu sampai model selesai dimuat.
func (e *Engine) waitReady(ctx context.Context) (*process, error) {
	limit := time.NewTimer(e.cfg.StartWait)
	defer limit.Stop()
	for {
		e.mu.Lock()
		p, changed := e.proc, e.changed
		e.mu.Unlock()
		if p != nil {
			return p, nil
		}
		select {
		case <-changed:
		case <-limit.C:
			return nil, ErrDown
		case <-ctx.Done():
			return nil, ctx.Err()
		}
	}
}

// Analyze membaca semua plat pada foto di `path`.
func (e *Engine) Analyze(ctx context.Context, path string) (*Result, error) {
	if e.queued.Add(1) > int64(e.cfg.MaxQueue)+1 {
		e.queued.Add(-1)
		return nil, ErrBusy
	}
	defer e.queued.Add(-1)

	enqueued := time.Now()
	select {
	case e.turn <- struct{}{}:
	case <-ctx.Done():
		return nil, ctx.Err()
	}
	defer func() { <-e.turn }()

	p, err := e.waitReady(ctx)
	if err != nil {
		return nil, err
	}

	id := strconv.FormatInt(e.nextID.Add(1), 10)
	line, _ := json.Marshal(map[string]string{"id": id, "path": path})
	started := time.Now()
	if _, err := p.stdin.Write(append(line, '\n')); err != nil {
		return nil, fmt.Errorf("%w: %v", ErrDown, err)
	}

	limit := time.NewTimer(e.cfg.Timeout)
	defer limit.Stop()
	for {
		select {
		case m := <-p.replies:
			if m.ID != id {
				continue // balasan terlambat dari permintaan sebelumnya
			}
			if !m.OK {
				return nil, &DomainError{Code: m.Code, Message: m.Message}
			}
			if m.Result == nil {
				return nil, fmt.Errorf("%w: balasan tanpa hasil", ErrDown)
			}
			e.record(time.Since(started))
			m.Result.QueueMs = started.Sub(enqueued).Milliseconds()
			return m.Result, nil
		case <-p.done:
			return nil, ErrDown
		case <-limit.C:
			e.discard(p) // proses macet; Run akan menghidupkan yang baru
			return nil, ErrTimeout
		case <-ctx.Done():
			return nil, ctx.Err()
		}
	}
}

func (e *Engine) record(d time.Duration) {
	e.processed.Add(1)
	e.mu.Lock()
	defer e.mu.Unlock()
	ms := float64(d.Milliseconds())
	if e.avgMs == 0 {
		e.avgMs = ms
	} else {
		e.avgMs += (ms - e.avgMs) * 0.2
	}
}

func (e *Engine) Status() Status {
	e.mu.Lock()
	defer e.mu.Unlock()
	return Status{
		State: e.state, Queue: int(e.queued.Load()), Processed: e.processed.Load(),
		AverageMs: int64(e.avgMs), LoadMs: e.ready.LoadMs, Models: e.ready.Models,
	}
}
