// Package samsat mencari kantor Samsat dari kode plat lewat data samsat.info.
//
// Yang dikirim keluar hanya kode wilayah dan satu huruf seri (misalnya BK dan A),
// bukan nomor plat lengkap.
//
// samsat.info biasanya menjawab dalam 0,3 detik, tetapi sesekali macet. Karena itu
// pencarian tidak pernah menahan hasil baca plat: percobaan kedua lewat sambungan
// baru dimulai sebelum yang pertama menyerah, dan kalau tetap telat, pencarian
// diteruskan di belakang supaya permintaan berikutnya langsung dapat jawabannya.
package samsat

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"log/slog"
	"net/http"
	"net/url"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"time"
)

const (
	Source = "https://samsat.info"

	hitTTL  = 30 * 24 * time.Hour // alamat kantor jarang berubah
	missTTL = 24 * time.Hour

	idle = 20 * time.Second // sambungan yang lama menganggur sering sudah putus diam-diam
)

// ErrSlow berarti jawabannya belum datang dalam batas tunggu; pencariannya tetap jalan.
var ErrSlow = errors.New("samsat.info belum menjawab")

// Office adalah kantor Samsat tempat kendaraan terdaftar.
type Office struct {
	Daerah        string `json:"daerah"`
	Provinsi      string `json:"provinsi"`
	WilayahSamsat string `json:"samsat"`
	AlamatSamsat  string `json:"alamat"`
}

type Config struct {
	BaseURL   string
	APIKey    string
	Wait      time.Duration   // batas menunggu jawaban sebelum hasil dikirim tanpa kantor Samsat
	Attempts  []time.Duration // kapan tiap percobaan dimulai, dihitung dari awal
	Limit     time.Duration   // batas seluruh pencarian, termasuk yang jalan di belakang
	CacheFile string          // kosong berarti hanya disimpan di memori
}

type Client struct {
	cfg   Config
	warm  *http.Client // memakai ulang sambungan
	fresh *http.Client // selalu sambungan baru, untuk percobaan ulang
	now   func() time.Time

	mu      sync.Mutex
	cache   map[string]entry
	flights map[string]*flight
	knocked time.Time
}

type entry struct {
	Office *Office   `json:"kantor"` // nil berarti tidak terdaftar di samsat.info
	At     time.Time `json:"waktu"`
}

type flight struct {
	done   chan struct{}
	office *Office
	err    error
}

func New(cfg Config) *Client {
	cfg.BaseURL = strings.TrimRight(cfg.BaseURL, "/")
	if cfg.Wait <= 0 {
		cfg.Wait = 2 * time.Second
	}
	if len(cfg.Attempts) == 0 {
		cfg.Attempts = []time.Duration{0, 600 * time.Millisecond, 2 * time.Second}
	}
	if cfg.Limit <= 0 {
		cfg.Limit = 12 * time.Second
	}
	base := http.DefaultTransport.(*http.Transport).Clone()
	base.IdleConnTimeout = idle
	once := base.Clone()
	once.DisableKeepAlives = true
	c := &Client{
		cfg: cfg, now: time.Now, cache: map[string]entry{}, flights: map[string]*flight{},
		warm: &http.Client{Transport: base}, fresh: &http.Client{Transport: once},
	}
	c.load()
	return c
}

// Prepare membuka sambungan lebih dulu tanpa meminta data apa pun. Dipanggil saat foto
// mulai dibaca, jadi begitu kode wilayahnya ketahuan, pencariannya tinggal bertanya.
func (c *Client) Prepare() {
	c.mu.Lock()
	recent := c.now().Sub(c.knocked) < idle/2
	if !recent {
		c.knocked = c.now()
	}
	c.mu.Unlock()
	root, err := url.Parse(c.cfg.BaseURL)
	if recent || err != nil {
		return
	}
	go func() {
		ctx, cancel := context.WithTimeout(context.Background(), c.cfg.Wait)
		defer cancel()
		req, err := http.NewRequestWithContext(ctx, http.MethodHead, root.Scheme+"://"+root.Host+"/", nil)
		if err != nil {
			return
		}
		if resp, err := c.warm.Do(req); err == nil {
			_ = resp.Body.Close()
		}
	}()
}

// Lookup mengembalikan nil tanpa error kalau wilayahnya tidak ada di samsat.info,
// dan ErrSlow kalau jawabannya belum datang.
func (c *Client) Lookup(ctx context.Context, prefix, suffix string) (*Office, error) {
	prefix, suffix = strings.ToUpper(prefix), strings.ToUpper(suffix)
	letter := seriesLetter(prefix, suffix)
	if prefix == "" || letter == "" {
		return nil, nil
	}
	key := prefix + "/" + letter

	c.mu.Lock()
	known, ok := c.cache[key]
	if ok && c.now().Sub(known.At) < ttl(known) {
		c.mu.Unlock()
		return known.Office, nil
	}
	f := c.flights[key]
	if f == nil {
		f = &flight{done: make(chan struct{})}
		c.flights[key] = f
		go c.search(key, prefix, letter, f)
	}
	c.mu.Unlock()
	if ok {
		return known.Office, nil // data lama dipakai dulu, yang baru menyusul di belakang
	}

	wait := time.NewTimer(c.cfg.Wait)
	defer wait.Stop()
	select {
	case <-f.done:
		return f.office, f.err
	case <-wait.C:
		return nil, ErrSlow
	case <-ctx.Done():
		return nil, ctx.Err()
	}
}

func ttl(e entry) time.Duration {
	if e.Office == nil {
		return missTTL
	}
	return hitTTL
}

// search menjalankan beberapa percobaan yang saling mendahului dan menyimpan jawaban pertama.
func (c *Client) search(key, prefix, letter string, f *flight) {
	ctx, cancel := context.WithTimeout(context.Background(), c.cfg.Limit)
	defer cancel()

	type answer struct {
		office *Office
		err    error
	}
	answers := make(chan answer, len(c.cfg.Attempts))
	for i, start := range c.cfg.Attempts {
		client := c.fresh
		if i == 0 {
			client = c.warm
		}
		go func() {
			select {
			case <-time.After(start):
				office, err := c.fetch(ctx, client, prefix, letter)
				answers <- answer{office, err}
			case <-ctx.Done():
				answers <- answer{nil, ctx.Err()}
			}
		}()
	}
	var got answer
	for range c.cfg.Attempts {
		if got = <-answers; got.err == nil {
			break
		}
	}

	c.mu.Lock()
	f.office, f.err = got.office, got.err
	delete(c.flights, key)
	if got.err == nil {
		c.cache[key] = entry{got.office, c.now()}
	}
	close(f.done)
	c.mu.Unlock()
	if got.err == nil {
		c.save()
	} else {
		slog.Warn("pencarian samsat gagal", "kunci", key, "error", got.err.Error())
	}
}

func (c *Client) fetch(ctx context.Context, client *http.Client, prefix, letter string) (*Office, error) {
	target := c.cfg.BaseURL + "/nopol/" + url.PathEscape(prefix) + "/belakang/" + url.PathEscape(letter)
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, target, nil)
	if err != nil {
		return nil, err
	}
	req.Header.Set("User-Agent", "plat-detection/2.0")
	if c.cfg.APIKey != "" {
		req.Header.Set("X-Goog-Api-Key", c.cfg.APIKey)
	}
	resp, err := client.Do(req)
	if err != nil {
		return nil, err
	}
	defer resp.Body.Close()
	if resp.StatusCode == http.StatusNotFound {
		return nil, nil
	}
	if resp.StatusCode != http.StatusOK {
		return nil, fmt.Errorf("samsat.info membalas status %d", resp.StatusCode)
	}

	var doc struct {
		Fields map[string]struct {
			StringValue string `json:"stringValue"`
		} `json:"fields"`
	}
	if err := json.NewDecoder(io.LimitReader(resp.Body, 1<<20)).Decode(&doc); err != nil {
		return nil, errors.New("balasan samsat.info tidak bisa dibaca")
	}
	get := func(name string) string { return strings.TrimSpace(doc.Fields[name].StringValue) }
	office := &Office{
		Daerah:        get("Daerah"),
		Provinsi:      strings.TrimSpace(strings.TrimPrefix(get("Provinsi"), "Provinsi ")),
		WilayahSamsat: get("Samsat"),
		AlamatSamsat:  get("Alamat"),
	}
	if *office == (Office{}) {
		return nil, nil
	}
	return office, nil
}

func (c *Client) load() {
	if c.cfg.CacheFile == "" {
		return
	}
	raw, err := os.ReadFile(c.cfg.CacheFile)
	if err != nil {
		return
	}
	saved := map[string]entry{}
	if err := json.Unmarshal(raw, &saved); err != nil {
		slog.Warn("simpanan samsat rusak dan diabaikan", "error", err.Error())
		return
	}
	c.cache = saved
}

// save menulis ke berkas sementara lalu mengganti nama, jadi tidak pernah setengah jadi.
func (c *Client) save() {
	if c.cfg.CacheFile == "" {
		return
	}
	c.mu.Lock()
	defer c.mu.Unlock()
	raw, err := json.Marshal(c.cache)
	if err == nil {
		err = os.MkdirAll(filepath.Dir(c.cfg.CacheFile), 0o755)
	}
	if err == nil {
		err = os.WriteFile(c.cfg.CacheFile+".baru", raw, 0o644)
	}
	if err == nil {
		err = os.Rename(c.cfg.CacheFile+".baru", c.cfg.CacheFile)
	}
	if err != nil {
		slog.Warn("simpanan samsat gagal ditulis", "error", err.Error())
	}
}

// lastLetter memuat kode wilayah yang daerahnya ditentukan huruf seri terakhir;
// selain itu ditentukan huruf seri pertama.
var lastLetter = map[string]bool{"G": true, "H": true, "K": true, "R": true, "AA": true, "AD": true, "DT": true}

func seriesLetter(prefix, suffix string) string {
	if suffix == "" {
		return ""
	}
	if lastLetter[prefix] {
		return suffix[len(suffix)-1:]
	}
	return suffix[:1]
}
