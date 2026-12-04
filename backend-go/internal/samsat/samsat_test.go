package samsat

import (
	"context"
	"errors"
	"net"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"sync"
	"sync/atomic"
	"testing"
	"time"
)

const medan = `{"fields":{"Daerah":{"stringValue":"Kota Medan"},"Provinsi":{"stringValue":"Provinsi Sumatera Utara"},"Samsat":{"stringValue":"Samsat Kota Medan"},"Alamat":{"stringValue":"Jl. Contoh"}}}`

func serve(t *testing.T, h http.HandlerFunc) string {
	t.Helper()
	srv := httptest.NewServer(h)
	t.Cleanup(func() { srv.CloseClientConnections(); srv.Close() })
	return srv.URL + "/"
}

func TestSeriesLetter(t *testing.T) {
	for _, c := range []struct{ prefix, suffix, want string }{
		{"BK", "AMQ", "A"}, {"H", "ABG", "G"}, {"AD", "XY", "Y"}, {"B", "", ""},
	} {
		if got := seriesLetter(c.prefix, c.suffix); got != c.want {
			t.Errorf("seriesLetter(%s, %s) = %q, seharusnya %q", c.prefix, c.suffix, got, c.want)
		}
	}
}

func TestLookupCachesAndHidesNumber(t *testing.T) {
	var calls atomic.Int32
	url := serve(t, func(w http.ResponseWriter, r *http.Request) {
		calls.Add(1)
		if r.URL.Path != "/nopol/BK/belakang/A" {
			http.NotFound(w, r)
			return
		}
		if r.URL.RawQuery != "" || r.Header.Get("X-Goog-Api-Key") != "" {
			t.Errorf("tanpa kunci seharusnya tidak mengirim parameter kunci: %q", r.URL.RawQuery)
		}
		_, _ = w.Write([]byte(medan))
	})
	c := New(Config{BaseURL: url})
	for range 3 {
		office, err := c.Lookup(context.Background(), "bk", "amq")
		if err != nil || office == nil || office.Daerah != "Kota Medan" || office.Provinsi != "Sumatera Utara" {
			t.Fatalf("office = %+v, %v", office, err)
		}
	}
	for range 2 {
		if office, err := c.Lookup(context.Background(), "PA", "X"); office != nil || err != nil {
			t.Fatalf("wilayah yang tidak ada: %+v, %v", office, err)
		}
	}
	if calls.Load() != 2 {
		t.Fatalf("dipanggil %d kali, seharusnya 2 karena disimpan", calls.Load())
	}
}

// Sambungan dibuka selagi foto masih dibaca, jadi pencariannya tinggal bertanya.
func TestPrepareOpensOneConnectionForTheLookup(t *testing.T) {
	var opened, knocks atomic.Int32
	srv := httptest.NewUnstartedServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Method == http.MethodHead {
			if r.URL.Path != "/" {
				t.Errorf("pembuka sambungan tidak boleh menyentuh datanya: %s", r.URL.Path)
			}
			knocks.Add(1)
			return
		}
		_, _ = w.Write([]byte(medan))
	}))
	srv.Config.ConnState = func(_ net.Conn, s http.ConnState) {
		if s == http.StateNew {
			opened.Add(1)
		}
	}
	srv.Start()
	t.Cleanup(srv.Close)

	c := New(Config{BaseURL: srv.URL + "/v1/data"})
	c.Prepare()
	c.Prepare() // yang kedua tidak perlu, sambungannya sudah ada
	for deadline := time.Now().Add(2 * time.Second); knocks.Load() == 0; time.Sleep(5 * time.Millisecond) {
		if time.Now().After(deadline) {
			t.Fatal("sambungan tidak pernah dibuka")
		}
	}
	time.Sleep(50 * time.Millisecond)
	if office, err := c.Lookup(context.Background(), "BK", "A"); err != nil || office == nil {
		t.Fatalf("office = %+v, %v", office, err)
	}
	if opened.Load() != 1 || knocks.Load() != 1 {
		t.Fatalf("%d sambungan dan %d ketukan, seharusnya masing-masing satu", opened.Load(), knocks.Load())
	}
}

// Kejadian nyata: permintaan pertama menggantung, padahal permintaan baru dijawab cepat.
func TestSecondAttemptRescuesAStuckRequest(t *testing.T) {
	var calls atomic.Int32
	url := serve(t, func(w http.ResponseWriter, r *http.Request) {
		if calls.Add(1) == 1 {
			<-r.Context().Done()
			return
		}
		_, _ = w.Write([]byte(medan))
	})
	c := New(Config{BaseURL: url, Wait: 2 * time.Second, Attempts: []time.Duration{0, 80 * time.Millisecond}})
	started := time.Now()
	office, err := c.Lookup(context.Background(), "BK", "A")
	if err != nil || office == nil || office.Daerah != "Kota Medan" {
		t.Fatalf("office = %+v, %v", office, err)
	}
	if took := time.Since(started); took > time.Second {
		t.Fatalf("butuh %v, percobaan kedua tidak menolong", took)
	}
}

func TestSlowAnswerDoesNotHoldTheResultAndArrivesLater(t *testing.T) {
	release := make(chan struct{})
	url := serve(t, func(w http.ResponseWriter, r *http.Request) {
		select {
		case <-release:
			_, _ = w.Write([]byte(medan))
		case <-r.Context().Done():
		}
	})
	c := New(Config{BaseURL: url, Wait: 40 * time.Millisecond, Attempts: []time.Duration{0}})
	var wg sync.WaitGroup
	for range 4 { // permintaan bersamaan untuk kode yang sama cukup satu pencarian
		wg.Add(1)
		go func() {
			defer wg.Done()
			if _, err := c.Lookup(context.Background(), "BK", "A"); !errors.Is(err, ErrSlow) {
				t.Errorf("err = %v, seharusnya ErrSlow", err)
			}
		}()
	}
	wg.Wait()
	close(release)
	for deadline := time.Now().Add(2 * time.Second); ; time.Sleep(10 * time.Millisecond) {
		if office, err := c.Lookup(context.Background(), "BK", "A"); err == nil && office != nil {
			return
		}
		if time.Now().After(deadline) {
			t.Fatal("jawaban yang datang belakangan tidak tersimpan")
		}
	}
}

func TestCacheSurvivesRestartAndOutage(t *testing.T) {
	var broken atomic.Bool
	url := serve(t, func(w http.ResponseWriter, _ *http.Request) {
		if broken.Load() {
			http.Error(w, "rusak", http.StatusInternalServerError)
			return
		}
		_, _ = w.Write([]byte(medan))
	})
	file := filepath.Join(t.TempDir(), "cache", "samsat.json")
	first := New(Config{BaseURL: url, CacheFile: file})
	if _, err := first.Lookup(context.Background(), "BK", "A"); err != nil {
		t.Fatal(err)
	}
	for deadline := time.Now().Add(2 * time.Second); ; time.Sleep(5 * time.Millisecond) {
		if _, err := os.Stat(file); err == nil {
			break
		}
		if time.Now().After(deadline) {
			t.Fatal("simpanan tidak ditulis")
		}
	}

	broken.Store(true)
	second := New(Config{BaseURL: url, CacheFile: file, Attempts: []time.Duration{0}})
	second.now = func() time.Time { return time.Now().Add(90 * 24 * time.Hour) } // sudah kedaluwarsa
	if office, err := second.Lookup(context.Background(), "BK", "A"); err != nil || office == nil {
		t.Fatalf("data lama seharusnya tetap dipakai saat samsat.info rusak: %+v, %v", office, err)
	}
	if _, err := second.Lookup(context.Background(), "D", "A"); err == nil {
		t.Fatal("tanpa data lama seharusnya error")
	}

	if err := os.WriteFile(file, []byte("{rusak"), 0o644); err != nil {
		t.Fatal(err)
	}
	if c := New(Config{BaseURL: url, CacheFile: file}); len(c.cache) != 0 {
		t.Fatal("berkas rusak seharusnya diabaikan")
	}
}
