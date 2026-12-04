package httpapi

import (
	"errors"
	"io"
	"mime"
	"net/http"
	"os"

	"plat-detection-system/backend-go/internal/errx"
)

var extensions = map[string]string{"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}

// ParseImageUpload menyimpan foto ke berkas sementara. Pemanggil wajib menjalankan
// cleanup supaya foto tidak tertinggal di server.
func ParseImageUpload(w http.ResponseWriter, r *http.Request, maxBytes int64) (path string, cleanup func(), err error) {
	if kind, _, _ := mime.ParseMediaType(r.Header.Get("Content-Type")); kind != "multipart/form-data" {
		return "", nil, errx.New("INVALID_CONTENT_TYPE", "content-type harus multipart/form-data", http.StatusBadRequest)
	}
	// Sedikit kelonggaran untuk pembatas dan header multipart.
	r.Body = http.MaxBytesReader(w, r.Body, maxBytes+64<<10)
	parts, err := r.MultipartReader()
	if err != nil {
		return "", nil, errx.Wrap(err, "INVALID_MULTIPART", "multipart form tidak valid", http.StatusBadRequest)
	}
	for {
		part, err := parts.NextPart()
		if errors.Is(err, io.EOF) {
			return "", nil, errx.New("MISSING_FILE", "field file tidak ditemukan (key: image)", http.StatusBadRequest)
		}
		if err != nil {
			return "", nil, uploadError(err)
		}
		if name := part.FormName(); (name != "image" && name != "file") || part.FileName() == "" {
			continue
		}
		return saveImage(part, maxBytes)
	}
}

func saveImage(src io.Reader, maxBytes int64) (string, func(), error) {
	head := make([]byte, 512)
	n, err := io.ReadFull(src, head)
	if n == 0 {
		return "", nil, errx.New("EMPTY_FILE", "file kosong", http.StatusBadRequest)
	}
	if err != nil && !errors.Is(err, io.ErrUnexpectedEOF) {
		return "", nil, uploadError(err)
	}
	head = head[:n]

	// Jenis berkas ditentukan dari isinya, bukan dari nama yang dikirim.
	ext, ok := extensions[http.DetectContentType(head)]
	if !ok {
		return "", nil, errx.New("UNSUPPORTED_MEDIA_TYPE", "format file tidak didukung (jpg/jpeg/png/webp)", http.StatusUnsupportedMediaType)
	}
	tmp, err := os.CreateTemp("", "plat-*"+ext)
	if err != nil {
		return "", nil, errx.Wrap(err, "TEMPFILE_FAILED", "gagal membuat file sementara", http.StatusInternalServerError)
	}
	cleanup := func() { _ = os.Remove(tmp.Name()) }
	fail := func(err error) (string, func(), error) {
		_ = tmp.Close()
		cleanup()
		return "", nil, err
	}

	if _, err := tmp.Write(head); err != nil {
		return fail(errx.Wrap(err, "UPLOAD_WRITE_FAILED", "gagal menyimpan file", http.StatusInternalServerError))
	}
	rest, err := io.Copy(tmp, src)
	if err != nil {
		return fail(uploadError(err))
	}
	if int64(n)+rest > maxBytes {
		return fail(tooLarge(nil))
	}
	if err := tmp.Close(); err != nil {
		return fail(errx.Wrap(err, "UPLOAD_WRITE_FAILED", "gagal menyimpan file", http.StatusInternalServerError))
	}
	return tmp.Name(), cleanup, nil
}

func tooLarge(err error) error {
	return errx.Wrap(err, "UPLOAD_TOO_LARGE", "file terlalu besar", http.StatusRequestEntityTooLarge)
}

func uploadError(err error) error {
	var limit *http.MaxBytesError
	if errors.As(err, &limit) {
		return tooLarge(err)
	}
	return errx.Wrap(err, "INVALID_MULTIPART", "multipart form tidak valid", http.StatusBadRequest)
}
