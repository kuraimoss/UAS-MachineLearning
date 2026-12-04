package httpapi

import (
	"context"
	"encoding/json"
	"net/http"
	"strconv"
	"time"

	"plat-detection-system/backend-go/internal/errx"
)

type ErrorBody struct {
	Code    string `json:"code"`
	Message string `json:"message"`
	Reason  string `json:"reason,omitempty"`
	Hint    string `json:"hint,omitempty"`
}

type Envelope[T any] struct {
	Status           string     `json:"status"`
	RequestID        string     `json:"request_id"`
	ProcessingTimeMs int64      `json:"processing_time_ms"`
	Data             *T         `json:"data,omitempty"`
	Error            *ErrorBody `json:"error,omitempty"`
	Meta             any        `json:"meta,omitempty"`
}

func WriteJSON(w http.ResponseWriter, status int, v any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	if w.Header().Get("Cache-Control") == "" {
		w.Header().Set("Cache-Control", "no-store")
	}
	w.WriteHeader(status)
	enc := json.NewEncoder(w)
	enc.SetEscapeHTML(false)
	_ = enc.Encode(v)
}

func WriteSuccess[T any](w http.ResponseWriter, ctx context.Context, start time.Time, data T, meta any) {
	WriteJSON(w, http.StatusOK, Envelope[T]{
		Status:           "success",
		RequestID:        RequestID(ctx),
		ProcessingTimeMs: time.Since(start).Milliseconds(),
		Data:             &data,
		Meta:             meta,
	})
}

func WriteError(w http.ResponseWriter, ctx context.Context, start time.Time, err error) {
	app, ok := errx.As(err)
	if !ok || app == nil {
		app = errx.New("INTERNAL_ERROR", "Terjadi kesalahan di server", http.StatusInternalServerError)
	}
	if app.HTTPStatus >= 500 && app.Err != nil {
		Logger(ctx).Error("permintaan gagal", "code", app.Code, "error", app.Err.Error())
	}
	if app.RetryAfter > 0 {
		w.Header().Set("Retry-After", strconv.Itoa(app.RetryAfter))
	}
	WriteJSON(w, app.HTTPStatus, Envelope[any]{
		Status:           "error",
		RequestID:        RequestID(ctx),
		ProcessingTimeMs: time.Since(start).Milliseconds(),
		Error:            &ErrorBody{Code: app.Code, Message: app.Message, Reason: app.Reason, Hint: app.Hint},
	})
}
