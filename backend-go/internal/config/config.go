package config

import (
	"bufio"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"time"
)

type Config struct {
	Addr   string
	WebDir string

	MaxUploadBytes int64

	PythonBin     string
	EngineScript  string
	EngineThreads int
	EngineQueue   int
	EngineTimeout time.Duration

	DetectPerMinute int
	LookupPerMinute int

	ScrapeTimeout time.Duration

	MinPlateConfidence float64

	SamsatFirestoreAPIKey  string
	SamsatFirestoreBaseURL string
	SamsatCacheFile        string
}

// Load membaca konfigurasi dari environment. Berkas .env di folder kerja ikut
// dibaca, tetapi environment yang sudah ada selalu menang. Semua nilai punya
// bawaan yang bisa langsung jalan, jadi server tidak lumpuh kalau environment
// gagal termuat oleh pengelola proses.
func Load() Config {
	loadDotEnv(".env")
	script := engineScript()
	return Config{
		Addr:                   envOr("ADDR", ":8080"),
		WebDir:                 envOr("WEB_DIR", "web"),
		MaxUploadBytes:         int64(envInt("MAX_UPLOAD_MB", 15)) * 1024 * 1024,
		PythonBin:              envOr("PYTHON_BIN", defaultPython(script)),
		EngineScript:           script,
		EngineThreads:          envInt("ENGINE_THREADS", 2),
		EngineQueue:            envInt("ENGINE_QUEUE", 8),
		EngineTimeout:          time.Duration(envInt("YOLO_TIMEOUT_SECONDS", 45)) * time.Second,
		DetectPerMinute:        envInt("DETECT_PER_MINUTE", 30),
		LookupPerMinute:        envInt("LOOKUP_PER_MINUTE", 90),
		ScrapeTimeout:          time.Duration(envInt("SCRAPE_TIMEOUT_SECONDS", 2)) * time.Second,
		MinPlateConfidence:     envFloat("MIN_PLATE_CONFIDENCE", 0.0),
		SamsatFirestoreAPIKey:  os.Getenv("SAMSAT_FIRESTORE_API_KEY"),
		SamsatFirestoreBaseURL: envOr("SAMSAT_FIRESTORE_BASE_URL", "https://firestore.googleapis.com/v1/projects/informasisamsat/databases/(default)/documents"),
		SamsatCacheFile:        envOr("SAMSAT_CACHE_FILE", defaultCacheFile()),
	}
}

// engineScript menentukan lokasi worker.py. YOLO_PY_SCRIPT yang lama menunjuk
// detect.py; worker.py berada di folder yang sama.
func engineScript() string {
	if v := strings.TrimSpace(os.Getenv("ENGINE_SCRIPT")); v != "" {
		return absolute(v)
	}
	if v := strings.TrimSpace(os.Getenv("YOLO_PY_SCRIPT")); v != "" {
		return absolute(filepath.Join(filepath.Dir(v), "worker.py"))
	}
	return absolute(filepath.Join("..", "backend-python", "worker.py"))
}

// defaultPython memilih Python milik project (.venv) kalau ada, di Linux maupun Windows.
func defaultPython(script string) string {
	venv := filepath.Join(filepath.Dir(script), ".venv")
	for _, path := range []string{filepath.Join(venv, "bin", "python"), filepath.Join(venv, "Scripts", "python.exe")} {
		if info, err := os.Stat(path); err == nil && !info.IsDir() {
			return path
		}
	}
	return "python3"
}

// defaultCacheFile berada di folder cache pengguna, di luar project.
func defaultCacheFile() string {
	dir, err := os.UserCacheDir()
	if err != nil {
		return ""
	}
	return filepath.Join(dir, "plat-detection", "samsat.json")
}

func absolute(path string) string {
	if abs, err := filepath.Abs(path); err == nil {
		return abs
	}
	return path
}

func loadDotEnv(path string) {
	file, err := os.Open(path)
	if err != nil {
		return
	}
	defer file.Close()
	lines := bufio.NewScanner(file)
	for lines.Scan() {
		line := strings.TrimSpace(lines.Text())
		if line == "" || strings.HasPrefix(line, "#") {
			continue
		}
		key, value, ok := strings.Cut(strings.TrimPrefix(line, "export "), "=")
		key = strings.TrimSpace(key)
		if !ok || key == "" {
			continue
		}
		if _, exists := os.LookupEnv(key); !exists {
			_ = os.Setenv(key, strings.Trim(strings.TrimSpace(value), `"'`))
		}
	}
}

func envOr(key, fallback string) string {
	if v := strings.TrimSpace(os.Getenv(key)); v != "" {
		return v
	}
	return fallback
}

func envInt(key string, fallback int) int {
	if n, err := strconv.Atoi(strings.TrimSpace(os.Getenv(key))); err == nil {
		return n
	}
	return fallback
}

func envFloat(key string, fallback float64) float64 {
	if n, err := strconv.ParseFloat(strings.TrimSpace(os.Getenv(key)), 64); err == nil {
		return n
	}
	return fallback
}
