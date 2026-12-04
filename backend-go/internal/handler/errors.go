package handler

import (
	"net/http"

	"plat-detection-system/backend-go/internal/errx"
)

func notFound() error {
	return errx.New("NOT_FOUND", "Alamat tidak ditemukan", http.StatusNotFound)
}
