package router

import (
	"net/http"
	"strings"

	"plat-detection-system/backend-go/internal/config"
	"plat-detection-system/backend-go/internal/engine"
	"plat-detection-system/backend-go/internal/handler"
	"plat-detection-system/backend-go/internal/httpapi"
	"plat-detection-system/backend-go/internal/samsat"
	"plat-detection-system/backend-go/internal/service"
)

// Engine adalah bagian mesin pembaca yang dibutuhkan web.
type Engine interface {
	service.Reader
	Status() engine.Status
}

func New(cfg config.Config, eng Engine) (http.Handler, error) {
	pages, err := handler.NewPages(cfg.WebDir)
	if err != nil {
		return nil, err
	}
	offices := samsat.New(samsat.Config{
		BaseURL: cfg.SamsatFirestoreBaseURL, APIKey: cfg.SamsatFirestoreAPIKey,
		Wait: cfg.ScrapeTimeout, CacheFile: cfg.SamsatCacheFile,
	})
	detect := service.NewDetectService(eng, offices, cfg.MinPlateConfidence)
	h := handler.New(cfg.MaxUploadBytes, detect, eng.Status)

	photos := httpapi.NewRateLimiter(cfg.DetectPerMinute, max(6, cfg.DetectPerMinute/3))
	lookups := httpapi.NewRateLimiter(cfg.LookupPerMinute, max(10, cfg.LookupPerMinute/3))

	mux := http.NewServeMux()
	mux.HandleFunc("GET /{$}", pages.Page("home"))
	mux.HandleFunc("GET /docs", pages.Page("docs"))
	mux.Handle("GET /static/", pages.Static())
	mux.HandleFunc("GET /robots.txt", pages.File("robots.txt", "text/plain; charset=utf-8"))
	mux.HandleFunc("GET /manifest.webmanifest", pages.File("manifest.webmanifest", "application/manifest+json"))
	mux.HandleFunc("GET /favicon.ico", pages.File("static/img/favicon.ico", "image/x-icon"))

	api := map[string]http.HandlerFunc{
		"POST /detect":      photos.Limit(h.Detect),
		"GET /lookup":       lookups.Limit(h.Lookup),
		"GET /regions":      h.Regions,
		"GET /status":       h.Status,
		"GET /health":       h.Healthz,
		"GET /healthz":      h.Healthz,
		"GET /openapi.json": pages.File("openapi.json", "application/json; charset=utf-8"),
	}
	for route, handle := range api {
		_, path, _ := strings.Cut(route, " ")
		open := httpapi.AllowAnyOrigin(handle)
		mux.HandleFunc(route, open)
		mux.HandleFunc("OPTIONS "+path, open)
	}
	mux.HandleFunc("/", pages.NotFound)

	var root http.Handler = mux
	root = httpapi.SecurityHeaders(root)
	root = httpapi.RecoverMiddleware(root)
	root = httpapi.LoggingMiddleware(root)
	root = httpapi.RequestIDMiddleware(root)
	return root, nil
}
