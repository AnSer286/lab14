// Сборщик новостей из RSS-лент (ЛР 14, вариант 4 — парсинг новостных сайтов).
// Опрашивает ленты параллельно горутинами и пишет результат в NDJSON:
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
	"path/filepath"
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
	flag.Parse()

	feeds, err := loadFeeds(*feedsPath)
	if err != nil {
		log.Fatalf("список лент: %v", err)
	}
	log.Printf("лент к опросу: %d", len(feeds))

	file, err := createOutputFile(*outPath)
	if err != nil {
		log.Fatalf("файл вывода: %v", err)
	}
	defer func() {
		if err := file.Close(); err != nil {
			log.Printf("закрытие файла: %v", err)
		}
	}()

	client := &http.Client{Timeout: *timeout}
	ctx := context.Background()

	// В задании 2 этот канал получит буфер, а запись станет пакетной.
	items := make(chan Item)
	go func() {
		CollectAll(ctx, client, feeds, items, func(url string, err error) {
			log.Printf("лента %s пропущена: %v", url, err)
		})
		close(items)
	}()

	encoder := json.NewEncoder(file)
	written := 0
	for item := range items {
		if err := encoder.Encode(item); err != nil {
			log.Fatalf("запись новости: %v", err)
		}
		written++
	}

	log.Printf("собрано новостей: %d -> %s", written, *outPath)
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

// createOutputFile создаёт файл вывода вместе с каталогом.
func createOutputFile(path string) (*os.File, error) {
	if dir := filepath.Dir(path); dir != "" && dir != "." {
		if err := os.MkdirAll(dir, 0o755); err != nil {
			return nil, err
		}
	}
	return os.Create(path)
}
