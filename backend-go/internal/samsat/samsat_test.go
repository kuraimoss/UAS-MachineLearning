package samsat

import (
	"context"
	"net/http"
	"net/http/httptest"
	"testing"
	"time"
)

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
	calls, broken := 0, false
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		calls++
		if broken {
			http.Error(w, "rusak", http.StatusInternalServerError)
			return
		}
		switch r.URL.Path {
		case "/nopol/BK/belakang/A":
			if r.URL.RawQuery != "" || r.Header.Get("X-Goog-Api-Key") != "" {
				t.Errorf("tanpa kunci seharusnya tidak mengirim parameter kunci: %q", r.URL.RawQuery)
			}
			_, _ = w.Write([]byte(`{"fields":{"Daerah":{"stringValue":"Kota Medan"},"Provinsi":{"stringValue":"Provinsi Sumatera Utara"},"Samsat":{"stringValue":"Samsat Medan Utara"},"Alamat":{"stringValue":"Jl. Contoh"}}}`))
		default:
			http.NotFound(w, r)
		}
	}))
	defer srv.Close()

	now := time.Now()
	c := New(srv.URL+"/", "", time.Second)
	c.now = func() time.Time { return now }
	for range 3 {
		office, err := c.Lookup(context.Background(), "bk", "amq")
		if err != nil || office == nil || office.Daerah != "Kota Medan" || office.Provinsi != "Sumatera Utara" {
			t.Fatalf("office = %+v, %v", office, err)
		}
	}
	if calls != 1 {
		t.Fatalf("dipanggil %d kali, seharusnya 1 karena disimpan", calls)
	}

	if office, err := c.Lookup(context.Background(), "PA", "X"); office != nil || err != nil {
		t.Fatalf("wilayah yang tidak ada: %+v, %v", office, err)
	}

	// Data lama tetap dipakai kalau layanan sedang rusak.
	broken, now = true, now.Add(48*time.Hour)
	if office, err := c.Lookup(context.Background(), "BK", "AMQ"); err != nil || office == nil {
		t.Fatalf("seharusnya memakai data lama: %+v, %v", office, err)
	}
	if _, err := c.Lookup(context.Background(), "D", "A"); err == nil {
		t.Fatal("tanpa data lama seharusnya error")
	}
}
