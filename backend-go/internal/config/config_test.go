package config

import (
	"os"
	"path/filepath"
	"testing"
)

func TestDotEnvDoesNotOverrideEnvironment(t *testing.T) {
	dir := t.TempDir()
	path := filepath.Join(dir, ".env")
	content := "# komentar\nUJI_ADA=dari-berkas\nUJI_BARU=\"isi berkas\"\nexport UJI_EKSPOR=ya\nbaris rusak\n"
	if err := os.WriteFile(path, []byte(content), 0o600); err != nil {
		t.Fatal(err)
	}
	t.Setenv("UJI_ADA", "dari-environment")
	for _, key := range []string{"UJI_BARU", "UJI_EKSPOR"} {
		t.Setenv(key, "")
		os.Unsetenv(key)
	}
	loadDotEnv(path)
	for key, want := range map[string]string{"UJI_ADA": "dari-environment", "UJI_BARU": "isi berkas", "UJI_EKSPOR": "ya"} {
		if got := os.Getenv(key); got != want {
			t.Errorf("%s = %q, seharusnya %q", key, got, want)
		}
	}
}

// Penyebab /detect mati total: proses berjalan tanpa variabel apa pun.
func TestWorksWithoutAnyVariables(t *testing.T) {
	root := t.TempDir()
	python := filepath.Join(root, "backend-python", ".venv", "bin", "python")
	if err := os.MkdirAll(filepath.Dir(python), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(python, nil, 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.MkdirAll(filepath.Join(root, "backend-go"), 0o755); err != nil {
		t.Fatal(err)
	}
	t.Chdir(filepath.Join(root, "backend-go"))
	for _, key := range []string{"ADDR", "PYTHON_BIN", "ENGINE_SCRIPT", "YOLO_PY_SCRIPT"} {
		t.Setenv(key, "")
	}
	cfg := Load()
	if filepath.Base(cfg.EngineScript) != "worker.py" || !filepath.IsAbs(cfg.EngineScript) {
		t.Errorf("EngineScript = %q", cfg.EngineScript)
	}
	if filepath.Base(filepath.Dir(filepath.Dir(cfg.PythonBin))) != ".venv" {
		t.Errorf("PythonBin = %q, seharusnya dari .venv", cfg.PythonBin)
	}
	if cfg.Addr != ":8080" || cfg.MaxUploadBytes != 15<<20 {
		t.Errorf("bawaan salah: %+v", cfg)
	}
}

func TestOldScriptVariableStillWorks(t *testing.T) {
	t.Setenv("ENGINE_SCRIPT", "")
	t.Setenv("YOLO_PY_SCRIPT", "/srv/backend-python/detect.py")
	if got := Load().EngineScript; got != "/srv/backend-python/worker.py" {
		t.Errorf("EngineScript = %q", got)
	}
}
