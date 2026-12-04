package main

import (
	"context"
	"errors"
	"log/slog"
	"net/http"
	"os"
	"os/signal"
	"syscall"
	"time"

	"plat-detection-system/backend-go/internal/config"
	"plat-detection-system/backend-go/internal/engine"
	"plat-detection-system/backend-go/internal/router"
)

func main() {
	slog.SetDefault(slog.New(slog.NewJSONHandler(os.Stdout, &slog.HandlerOptions{Level: slog.LevelInfo})))
	if err := run(); err != nil {
		slog.Error("server berhenti", "error", err.Error())
		os.Exit(1)
	}
}

func run() error {
	cfg := config.Load()
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()

	eng := engine.New(engine.Config{
		PythonBin: cfg.PythonBin,
		Script:    cfg.EngineScript,
		Threads:   cfg.EngineThreads,
		MaxQueue:  cfg.EngineQueue,
		Timeout:   cfg.EngineTimeout,
	}, slog.Default())
	engineDone := make(chan struct{})
	go func() {
		defer close(engineDone)
		eng.Run(ctx)
	}()

	handler, err := router.New(cfg, eng)
	if err != nil {
		return err
	}
	srv := &http.Server{
		Addr:              cfg.Addr,
		Handler:           handler,
		ReadHeaderTimeout: 10 * time.Second,
		ReadTimeout:       90 * time.Second, // unggahan dari jaringan seluler bisa lambat
		WriteTimeout:      3 * time.Minute,  // unggah + antre + baca
		IdleTimeout:       2 * time.Minute,
		MaxHeaderBytes:    32 << 10,
	}

	failed := make(chan error, 1)
	go func() {
		slog.Info("listening", "addr", cfg.Addr, "python", cfg.PythonBin, "worker", cfg.EngineScript)
		failed <- srv.ListenAndServe()
	}()

	select {
	case err := <-failed:
		if !errors.Is(err, http.ErrServerClosed) {
			return err
		}
	case <-ctx.Done():
	}
	slog.Info("mematikan server")
	closing, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	_ = srv.Shutdown(closing)
	stop()
	<-engineDone
	return nil
}
