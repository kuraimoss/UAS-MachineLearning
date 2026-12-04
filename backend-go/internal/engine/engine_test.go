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
	"strings"
	"sync"
	"testing"
	"time"
)

// Biner tes ini berperan sebagai worker palsu kalau FAKE_WORKER diisi.
func TestMain(m *testing.M) {
	if mode := os.Getenv("FAKE_WORKER"); mode != "" {
		fakeWorker(mode)
		return
	}
	os.Exit(m.Run())
}

func fakeWorker(mode string) {
	if mode == "never-ready" {
		time.Sleep(time.Hour)
	}
	fmt.Println(`{"event":"ready","load_ms":7,"models":{"ocr":"palsu"}}`)
	in := bufio.NewScanner(os.Stdin)
	for in.Scan() {
		var req struct{ ID, Path string }
		_ = json.Unmarshal(in.Bytes(), &req)
		switch {
		case strings.Contains(req.Path, "kosong"):
			fmt.Printf(`{"id":%q,"ok":false,"code":"NO_PLATE","message":"Plat tidak ditemukan"}`+"\n", req.ID)
		case strings.Contains(req.Path, "mati"):
			os.Exit(3)
		case strings.Contains(req.Path, "macet"):
			time.Sleep(time.Hour)
		case strings.Contains(req.Path, "lambat"):
			time.Sleep(150 * time.Millisecond)
			fallthrough
		default:
			fmt.Printf(`{"id":%q,"ok":true,"result":{"plates":[{"text":"BK4272AMQ"}],"image":{"width":10,"height":5}}}`+"\n", req.ID)
		}
	}
}

func start(t *testing.T, mode string, cfg Config) *Engine {
	t.Helper()
	t.Setenv("FAKE_WORKER", mode)
	cfg.PythonBin, cfg.Script = os.Args[0], os.Args[0]
	e := New(cfg, slog.New(slog.NewTextHandler(io.Discard, nil)))
	ctx, cancel := context.WithCancel(context.Background())
	stopped := make(chan struct{})
	go func() { e.Run(ctx); close(stopped) }()
	t.Cleanup(func() {
		cancel()
		select {
		case <-stopped:
		case <-time.After(5 * time.Second):
			t.Error("engine tidak berhenti")
		}
	})
	return e
}

func TestAnalyze(t *testing.T) {
	e := start(t, "ok", Config{MaxQueue: 2})
	res, err := e.Analyze(context.Background(), "foto.jpg")
	if err != nil || len(res.Plates) != 1 || res.Plates[0].Text != "BK4272AMQ" {
		t.Fatalf("hasil = %+v, %v", res, err)
	}
	if s := e.Status(); s.State != StateReady || s.Processed != 1 || s.Models["ocr"] != "palsu" {
		t.Fatalf("status = %+v", s)
	}
}

func TestNoPlateIsDomainError(t *testing.T) {
	e := start(t, "ok", Config{})
	_, err := e.Analyze(context.Background(), "kosong.jpg")
	var domain *DomainError
	if !errors.As(err, &domain) || domain.Code != "NO_PLATE" {
		t.Fatalf("err = %v", err)
	}
}

func TestRecoversAfterCrash(t *testing.T) {
	e := start(t, "ok", Config{})
	if _, err := e.Analyze(context.Background(), "mati.jpg"); !errors.Is(err, ErrDown) {
		t.Fatalf("err = %v, seharusnya ErrDown", err)
	}
	if _, err := e.Analyze(context.Background(), "foto.jpg"); err != nil {
		t.Fatalf("seharusnya pulih sendiri: %v", err)
	}
}

func TestTimeoutRestartsWorker(t *testing.T) {
	e := start(t, "ok", Config{Timeout: 200 * time.Millisecond})
	if _, err := e.Analyze(context.Background(), "macet.jpg"); !errors.Is(err, ErrTimeout) {
		t.Fatalf("err = %v, seharusnya ErrTimeout", err)
	}
	if _, err := e.Analyze(context.Background(), "foto.jpg"); err != nil {
		t.Fatalf("seharusnya pulih setelah macet: %v", err)
	}
}

func TestQueueLimit(t *testing.T) {
	e := start(t, "ok", Config{MaxQueue: 1})
	if _, err := e.Analyze(context.Background(), "foto.jpg"); err != nil {
		t.Fatal(err)
	}
	var wg sync.WaitGroup
	results := make(chan error, 6)
	for range 6 {
		wg.Add(1)
		go func() {
			defer wg.Done()
			_, err := e.Analyze(context.Background(), "lambat.jpg")
			results <- err
		}()
	}
	wg.Wait()
	close(results)
	busy := 0
	for err := range results {
		if errors.Is(err, ErrBusy) {
			busy++
		} else if err != nil {
			t.Fatalf("err = %v", err)
		}
	}
	if busy != 4 {
		t.Fatalf("ditolak %d, seharusnya 4 (1 diproses, 1 menunggu)", busy)
	}
}

func TestCancelledRequestDoesNotConfuseNext(t *testing.T) {
	e := start(t, "ok", Config{})
	ctx, cancel := context.WithTimeout(context.Background(), 400*time.Millisecond)
	defer cancel()
	_, _ = e.Analyze(context.Background(), "foto.jpg")
	short, stop := context.WithTimeout(ctx, 20*time.Millisecond)
	defer stop()
	if _, err := e.Analyze(short, "lambat.jpg"); !errors.Is(err, context.DeadlineExceeded) {
		t.Fatalf("err = %v", err)
	}
	if _, err := e.Analyze(context.Background(), "kosong.jpg"); err == nil {
		t.Fatal("permintaan kedua menerima balasan milik permintaan pertama")
	}
}

func TestDownWhenNeverReady(t *testing.T) {
	e := start(t, "never-ready", Config{StartWait: 100 * time.Millisecond})
	if _, err := e.Analyze(context.Background(), "foto.jpg"); !errors.Is(err, ErrDown) {
		t.Fatalf("err = %v, seharusnya ErrDown", err)
	}
}
