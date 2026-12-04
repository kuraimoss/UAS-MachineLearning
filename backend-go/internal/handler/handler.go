package handler

import (
	"net/http"
	"time"

	"plat-detection-system/backend-go/internal/engine"
	"plat-detection-system/backend-go/internal/httpapi"
	"plat-detection-system/backend-go/internal/region"
	"plat-detection-system/backend-go/internal/service"
)

type Handler struct {
	maxUpload int64
	detect    *service.DetectService
	status    func() engine.Status
}

func New(maxUpload int64, detect *service.DetectService, status func() engine.Status) *Handler {
	return &Handler{maxUpload: maxUpload, detect: detect, status: status}
}

// Healthz menjawab apakah server web hidup. Kesiapan mesin pembaca ada di Status.
func (h *Handler) Healthz(w http.ResponseWriter, r *http.Request) {
	httpapi.WriteJSON(w, http.StatusOK, map[string]any{
		"ok":         true,
		"engine":     h.status().State,
		"request_id": httpapi.RequestID(r.Context()),
	})
}

func (h *Handler) Status(w http.ResponseWriter, _ *http.Request) {
	httpapi.WriteJSON(w, http.StatusOK, h.status())
}

func (h *Handler) Detect(w http.ResponseWriter, r *http.Request) {
	start := time.Now()
	path, cleanup, err := httpapi.ParseImageUpload(w, r, h.maxUpload)
	if err != nil {
		httpapi.WriteError(w, r.Context(), start, err)
		return
	}
	defer cleanup()

	data, meta, err := h.detect.Detect(r.Context(), path)
	if err != nil {
		httpapi.WriteError(w, r.Context(), start, err)
		return
	}
	httpapi.WriteSuccess(w, r.Context(), start, data, meta)
}

// Lookup mencari wilayah dari plat yang diketik: /lookup?plate=BK4272AMQ
func (h *Handler) Lookup(w http.ResponseWriter, r *http.Request) {
	start := time.Now()
	data, warnings, err := h.detect.Lookup(r.Context(), r.URL.Query().Get("plate"))
	if err != nil {
		httpapi.WriteError(w, r.Context(), start, err)
		return
	}
	var meta any
	if len(warnings) > 0 {
		meta = map[string]any{"warnings": warnings}
	}
	httpapi.WriteSuccess(w, r.Context(), start, data, meta)
}

func (h *Handler) Regions(w http.ResponseWriter, r *http.Request) {
	w.Header().Set("Cache-Control", "public, max-age=3600")
	httpapi.WriteSuccess(w, r.Context(), time.Now(), region.All(), nil)
}
