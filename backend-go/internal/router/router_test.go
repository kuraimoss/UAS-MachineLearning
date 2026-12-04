package router

import (
	"bytes"
	"context"
	"encoding/json"
	"io"
	"log/slog"
	"mime/multipart"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"testing"

	"plat-detection-system/backend-go/internal/config"
	"plat-detection-system/backend-go/internal/engine"
)

type fakeEngine struct{ path string }

func (f *fakeEngine) Analyze(_ context.Context, path string) (*engine.Result, error) {
	f.path = path
	if _, err := os.Stat(path); err != nil {
		return nil, err
	}
	return &engine.Result{Plates: []engine.Plate{{Text: "PA1234X", Prefix: "PA", Number: "1234", Suffix: "X", Confidence: 0.9}}}, nil
}

func (f *fakeEngine) Status() engine.Status { return engine.Status{State: engine.StateReady} }

func newServer(t *testing.T) (*httptest.Server, *fakeEngine) {
	t.Helper()
	slog.SetDefault(slog.New(slog.NewTextHandler(io.Discard, nil)))
	samsat := httptest.NewServer(http.NotFoundHandler())
	t.Cleanup(samsat.Close)
	eng := &fakeEngine{}
	h, err := New(config.Config{WebDir: filepath.Join("..", "..", "web"), MaxUploadBytes: 1 << 20, DetectPerMinute: 6000, LookupPerMinute: 6000, SamsatFirestoreBaseURL: samsat.URL}, eng)
	if err != nil {
		t.Fatal(err)
	}
	srv := httptest.NewServer(h)
	t.Cleanup(srv.Close)
	return srv, eng
}

func get(t *testing.T, url, accept string) (*http.Response, string) {
	t.Helper()
	req, _ := http.NewRequest(http.MethodGet, url, nil)
	req.Header.Set("Accept", accept)
	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		t.Fatal(err)
	}
	defer resp.Body.Close()
	body, _ := io.ReadAll(resp.Body)
	return resp, string(body)
}

// Semua berkas yang dirujuk halaman harus ada, termasuk yang dirujuk dari CSS.
func TestPagesAndTheirFiles(t *testing.T) {
	srv, _ := newServer(t)
	refs := regexp.MustCompile(`(?:src|href|content|data-sumber|data-contoh)="(?:` + regexp.QuoteMeta(srv.URL) + `)?(/[^"#?]+(?:\?v=[0-9a-f]+)?)(?:#[^"]*)?"`)
	for _, page := range []string{"/", "/docs"} {
		resp, body := get(t, srv.URL+page, "text/html")
		if resp.StatusCode != http.StatusOK || !strings.Contains(body, "</html>") {
			t.Fatalf("%s = %d", page, resp.StatusCode)
		}
		if csp := resp.Header.Get("Content-Security-Policy"); !strings.Contains(csp, "script-src 'self'") {
			t.Errorf("CSP %s = %q", page, csp)
		}
		if strings.Contains(body, "<script>") || regexp.MustCompile(`\son\w+="`).MatchString(body) {
			t.Errorf("%s memakai skrip inline yang akan diblokir CSP", page)
		}
		seen := map[string]bool{}
		for _, m := range refs.FindAllStringSubmatch(body, -1) {
			if seen[m[1]] {
				continue
			}
			seen[m[1]] = true
			r, css := get(t, srv.URL+m[1], "*/*")
			if r.StatusCode != http.StatusOK {
				t.Errorf("%s merujuk %s yang membalas %d", page, m[1], r.StatusCode)
			}
			if strings.Contains(m[1], "?v=") && !strings.Contains(r.Header.Get("Cache-Control"), "immutable") {
				t.Errorf("%s tidak boleh disimpan selamanya: %q", m[1], r.Header.Get("Cache-Control"))
			}
			if strings.Contains(m[1], ".css") {
				for _, u := range regexp.MustCompile(`url\((/[^)]+)\)`).FindAllStringSubmatch(css, -1) {
					if r, _ := get(t, srv.URL+u[1], "*/*"); r.StatusCode != http.StatusOK {
						t.Errorf("CSS merujuk %s yang membalas %d", u[1], r.StatusCode)
					}
				}
			}
		}
		if len(seen) < 5 {
			t.Errorf("%s hanya merujuk %d berkas; polanya mungkin salah", page, len(seen))
		}
	}
}

func TestNotFound(t *testing.T) {
	srv, _ := newServer(t)
	if resp, body := get(t, srv.URL+"/tidak/ada", "text/html"); resp.StatusCode != 404 || !strings.Contains(body, "Jalannya buntu") {
		t.Errorf("halaman 404 = %d", resp.StatusCode)
	}
	for _, path := range []string{"/tidak/ada", "/static/", "/static/css/", "/static/../templates/home.html"} {
		if resp, body := get(t, srv.URL+path, "*/*"); resp.StatusCode != 404 {
			t.Errorf("%s = %d %.80s", path, resp.StatusCode, body)
		}
	}
}

func upload(t *testing.T, url, field, name string, content []byte) (int, map[string]any) {
	t.Helper()
	var buf bytes.Buffer
	form := multipart.NewWriter(&buf)
	part, _ := form.CreateFormFile(field, name)
	_, _ = part.Write(content)
	_ = form.Close()
	resp, err := http.Post(url+"/detect", form.FormDataContentType(), &buf)
	if err != nil {
		t.Fatal(err)
	}
	defer resp.Body.Close()
	var out map[string]any
	if err := json.NewDecoder(resp.Body).Decode(&out); err != nil {
		t.Fatal(err)
	}
	return resp.StatusCode, out
}

func TestUpload(t *testing.T) {
	srv, eng := newServer(t)
	jpeg := append([]byte("\xff\xd8\xff\xe0\x00\x10JFIF\x00"), make([]byte, 2000)...)

	code, out := upload(t, srv.URL, "image", "../../etc/plat.exe", jpeg)
	if code != http.StatusOK || out["status"] != "success" {
		t.Fatalf("foto sah ditolak: %d %v", code, out)
	}
	if filepath.Ext(eng.path) != ".jpg" || filepath.Dir(eng.path) != filepath.Clean(os.TempDir()) {
		t.Errorf("nama berkas dari klien memengaruhi lokasi: %s", eng.path)
	}
	if _, err := os.Stat(eng.path); !os.IsNotExist(err) {
		t.Errorf("foto tertinggal di server: %s", eng.path)
	}

	cases := []struct {
		field   string
		content []byte
		status  int
		code    string
	}{
		{"image", []byte("<script>alert(1)</script>"), 415, "UNSUPPORTED_MEDIA_TYPE"},
		{"image", nil, 400, "EMPTY_FILE"},
		{"lain", jpeg, 400, "MISSING_FILE"},
		{"image", append(jpeg, make([]byte, 1<<20)...), 413, "UPLOAD_TOO_LARGE"},
		{"image", append(jpeg, make([]byte, 3<<20)...), 413, "UPLOAD_TOO_LARGE"},
	}
	for _, c := range cases {
		status, out := upload(t, srv.URL, c.field, "a.jpg", c.content)
		if body, _ := out["error"].(map[string]any); status != c.status || body["code"] != c.code {
			t.Errorf("%s %d byte => %d %v, seharusnya %d %s", c.field, len(c.content), status, out["error"], c.status, c.code)
		}
	}
	left, _ := filepath.Glob(filepath.Join(os.TempDir(), "plat-*.jpg"))
	if len(left) > 0 {
		t.Errorf("berkas sementara tertinggal: %v", left)
	}
}

func TestAPIFromOtherOrigins(t *testing.T) {
	srv, _ := newServer(t)
	resp, body := get(t, srv.URL+"/regions", "application/json")
	if resp.Header.Get("Access-Control-Allow-Origin") != "*" || !strings.Contains(body, `"kode":"BK"`) {
		t.Errorf("/regions = %v %.80s", resp.Header, body)
	}
	req, _ := http.NewRequest(http.MethodOptions, srv.URL+"/detect", nil)
	pre, err := http.DefaultClient.Do(req)
	if err != nil || pre.StatusCode != http.StatusNoContent || !strings.Contains(pre.Header.Get("Access-Control-Allow-Methods"), "POST") {
		t.Errorf("preflight = %v %v", pre, err)
	}
	if resp, _ := get(t, srv.URL+"/", "text/html"); resp.Header.Get("Access-Control-Allow-Origin") != "" {
		t.Error("halaman web tidak perlu dibuka untuk asal lain")
	}
	var spec struct {
		Paths map[string]any `json:"paths"`
	}
	_, raw := get(t, srv.URL+"/openapi.json", "*/*")
	if err := json.Unmarshal([]byte(raw), &spec); err != nil || len(spec.Paths) < 5 {
		t.Errorf("openapi.json tidak valid: %v", err)
	}
}
