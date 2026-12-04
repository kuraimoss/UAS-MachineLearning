package handler

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"fmt"
	"html/template"
	"io/fs"
	"net/http"
	"os"
	"path"
	"path/filepath"
	"strings"
	"sync"
	"time"

	"plat-detection-system/backend-go/internal/httpapi"
	"plat-detection-system/backend-go/internal/region"
)

// Pages merender halaman HTML dari folder web. Template dan berkas statis dibaca
// ulang kalau berubah, jadi penyesuaian tampilan tidak perlu menyalakan ulang server.
type Pages struct {
	dir string

	mu        sync.Mutex
	stamp     time.Time
	templates map[string]*template.Template
	versions  map[string]version
}

type version struct {
	modified time.Time
	size     int64
	hash     string
}

type pageData struct {
	Page    string
	Origin  string
	Year    int
	Islands []island
	Areas   []region.Area
	Total   int
}

type island struct {
	Name  string
	Areas []region.Area
}

func NewPages(dir string) (*Pages, error) {
	p := &Pages{dir: dir, versions: map[string]version{}}
	if _, err := p.load(); err != nil {
		return nil, err
	}
	return p, nil
}

func (p *Pages) load() (map[string]*template.Template, error) {
	files, err := filepath.Glob(filepath.Join(p.dir, "templates", "*.html"))
	if err != nil || len(files) == 0 {
		return nil, fmt.Errorf("template tidak ditemukan di %s", p.dir)
	}
	var newest time.Time
	for _, f := range files {
		if info, err := os.Stat(f); err == nil && info.ModTime().After(newest) {
			newest = info.ModTime()
		}
	}
	p.mu.Lock()
	defer p.mu.Unlock()
	if p.templates != nil && !newest.After(p.stamp) {
		return p.templates, nil
	}
	layout := filepath.Join(p.dir, "templates", "layout.html")
	loaded := map[string]*template.Template{}
	for _, f := range files {
		name := strings.TrimSuffix(filepath.Base(f), ".html")
		if name == "layout" {
			continue
		}
		t, err := template.New("layout.html").Funcs(template.FuncMap{"asset": p.asset, "join": strings.Join}).ParseFiles(layout, f)
		if err != nil {
			return nil, err
		}
		loaded[name] = t
	}
	p.templates, p.stamp = loaded, newest
	return loaded, nil
}

// asset memberi alamat berkas statis beserta sidik isinya. Cloudflare dan browser
// boleh menyimpannya selamanya, karena isi baru berarti alamat baru.
func (p *Pages) asset(name string) (string, error) {
	file := filepath.Join(p.dir, "static", filepath.FromSlash(path.Clean("/"+name)))
	info, err := os.Stat(file)
	if err != nil {
		return "", err
	}
	url := "/static/" + strings.TrimPrefix(name, "/") + "?v="
	if v, ok := p.versions[name]; ok && v.modified.Equal(info.ModTime()) && v.size == info.Size() {
		return url + v.hash, nil
	}
	content, err := os.ReadFile(file)
	if err != nil {
		return "", err
	}
	sum := sha256.Sum256(content)
	v := version{info.ModTime(), info.Size(), hex.EncodeToString(sum[:5])}
	p.versions[name] = v
	return url + v.hash, nil
}

func (p *Pages) render(w http.ResponseWriter, r *http.Request, name string, status int) {
	templates, err := p.load()
	if err != nil {
		httpapi.WriteError(w, r.Context(), time.Now(), err)
		return
	}
	data := pageData{Page: name, Origin: origin(r), Year: time.Now().Year(), Islands: islands(), Areas: region.All(), Total: len(region.All())}
	var out bytes.Buffer
	p.mu.Lock() // asset memakai peta versions
	err = templates[name].Execute(&out, data)
	p.mu.Unlock()
	if err != nil {
		httpapi.Logger(r.Context()).Error("render halaman gagal", "halaman", name, "error", err.Error())
		httpapi.WriteError(w, r.Context(), time.Now(), err)
		return
	}
	w.Header().Set("Content-Type", "text/html; charset=utf-8")
	w.Header().Set("Cache-Control", "no-cache")
	w.WriteHeader(status)
	_, _ = w.Write(out.Bytes())
}

func (p *Pages) Page(name string) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) { p.render(w, r, name, http.StatusOK) }
}

// NotFound memberi halaman untuk browser dan JSON untuk klien API.
func (p *Pages) NotFound(w http.ResponseWriter, r *http.Request) {
	if strings.Contains(r.Header.Get("Accept"), "text/html") {
		p.render(w, r, "404", http.StatusNotFound)
		return
	}
	httpapi.WriteError(w, r.Context(), time.Now(), notFound())
}

// Static menyajikan berkas tanpa daftar isi folder.
func (p *Pages) Static() http.Handler {
	files := http.StripPrefix("/static/", http.FileServerFS(noListing{os.DirFS(filepath.Join(p.dir, "static"))}))
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Access-Control-Allow-Origin", "*") // gambar dan font ini memang untuk umum
		if r.URL.Query().Has("v") || strings.HasPrefix(r.URL.Path, "/static/fonts/") {
			w.Header().Set("Cache-Control", "public, max-age=31536000, immutable")
		} else {
			w.Header().Set("Cache-Control", "no-cache")
		}
		files.ServeHTTP(w, r)
	})
}

// File menyajikan satu berkas dari folder web, misalnya favicon.
func (p *Pages) File(name, contentType string) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", contentType)
		w.Header().Set("Cache-Control", "public, max-age=3600")
		http.ServeFile(w, r, filepath.Join(p.dir, filepath.FromSlash(name)))
	}
}

type noListing struct{ fs.FS }

func (n noListing) Open(name string) (fs.File, error) {
	file, err := n.FS.Open(name)
	if err != nil {
		return nil, err
	}
	if info, err := file.Stat(); err != nil || info.IsDir() {
		_ = file.Close()
		return nil, fs.ErrNotExist
	}
	return file, nil
}

func origin(r *http.Request) string {
	scheme := "http"
	if r.TLS != nil || r.Header.Get("X-Forwarded-Proto") == "https" {
		scheme = "https"
	}
	return scheme + "://" + r.Host
}

func islands() []island {
	var out []island
	for _, a := range region.All() {
		if len(out) == 0 || out[len(out)-1].Name != a.Island {
			out = append(out, island{Name: a.Island})
		}
		last := &out[len(out)-1]
		last.Areas = append(last.Areas, a)
	}
	return out
}
