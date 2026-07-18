// Сборщик новостей из RSS-лент (ЛР 14, вариант 4 — парсинг новостных сайтов).
// Опрашивает ленты параллельно горутинами и пишет результат в NDJSON пачками:
// один JSON-объект на строку.
package main

import (
	"context"
	"encoding/json"
	"flag"
	"fmt"
	"log"
	"net/http"
	"os"
	"os/signal"
	"syscall"
	"time"
)

// feedsConfig — файл со списком лент.
type feedsConfig struct {
	Feeds []string `json:"feeds"`
}

func main() {
	feedsPath := flag.String("feeds", "feeds.json", "JSON-файл со списком RSS-лент")
	outPath := flag.String("out", "../data/news.ndjson", "куда писать NDJSON")
	timeout := flag.Duration("timeout", 15*time.Second, "таймаут запроса к ленте")
	batchSize := flag.Int("batch", 50, "сколько новостей копить перед записью")
	flushEvery := flag.Duration("flush-interval", 2*time.Second, "как часто сбрасывать неполную пачку")
	bufferSize := flag.Int("buffer", 200, "размер буфера канала между сбором и записью")
	flag.Parse()

	feeds, err := loadFeeds(*feedsPath)
	if err != nil {
		log.Fatalf("список лент: %v", err)
	}
	log.Printf("лент к опросу: %d", len(feeds))

	writer, err := NewBatchWriter(*outPath, *batchSize)
	if err != nil {
		log.Fatalf("файл вывода: %v", err)
	}

	client := &http.Client{Timeout: *timeout}

	// Graceful shutdown (задание 3): по SIGINT/SIGTERM контекст отменяется,
	// сбор прекращается, а писатель дописывает уже полученные новости.
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()

	// Буферизованный канал развязывает сбор и запись: горутины-сборщики не
	// ждут диск, писатель не ждёт сеть.
	items := make(chan Item, *bufferSize)
	go func() {
		CollectAll(ctx, client, feeds, items, func(url string, err error) {
			log.Printf("лента %s пропущена: %v", url, err)
		})
		close(items)
	}()

	runErr := writer.Run(ctx, items, *flushEvery)
	closeErr := writer.Close()

	written, batches := writer.Stats()
	if ctx.Err() != nil {
		log.Printf("получен сигнал остановки: буфер дописан, данные не потеряны")
	}
	log.Printf("записано новостей: %d, пачек: %d -> %s", written, batches, *outPath)

	if runErr != nil {
		log.Fatalf("запись данных: %v", runErr)
	}
	if closeErr != nil {
		log.Fatalf("закрытие файла: %v", closeErr)
	}
}

// loadFeeds читает список лент из JSON-файла.
func loadFeeds(path string) ([]string, error) {
	data, err := os.ReadFile(path)
	if err != nil {
		return nil, err
	}
	var config feedsConfig
	if err := json.Unmarshal(data, &config); err != nil {
		return nil, fmt.Errorf("разбор %s: %w", path, err)
	}
	if len(config.Feeds) == 0 {
		return nil, fmt.Errorf("в %s не указано ни одной ленты", path)
	}
	return config.Feeds, nil
}
