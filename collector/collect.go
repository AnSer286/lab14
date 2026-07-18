package main

import (
	"context"
	"fmt"
	"io"
	"net/http"
	"sync"
	"time"
)

// maxFeedBytes ограничивает размер ответа: без лимита «бесконечная» лента
// съела бы всю память сборщика.
const maxFeedBytes = 8 << 20 // 8 МБ

// userAgent — вежливо представляемся: анонимные парсеры часто банят.
const userAgent = "lab14-news-collector/1.0"

// FetchFeed скачивает одну ленту и разбирает её.
func FetchFeed(
	ctx context.Context,
	client *http.Client,
	url string,
	now func() time.Time,
) ([]Item, error) {
	request, err := http.NewRequestWithContext(ctx, http.MethodGet, url, nil)
	if err != nil {
		return nil, fmt.Errorf("%s: запрос: %w", url, err)
	}
	request.Header.Set("User-Agent", userAgent)

	response, err := client.Do(request)
	if err != nil {
		return nil, fmt.Errorf("%s: загрузка: %w", url, err)
	}
	defer response.Body.Close()

	if response.StatusCode != http.StatusOK {
		return nil, fmt.Errorf("%s: неожиданный статус %d", url, response.StatusCode)
	}

	data, err := io.ReadAll(io.LimitReader(response.Body, maxFeedBytes))
	if err != nil {
		return nil, fmt.Errorf("%s: чтение ответа: %w", url, err)
	}

	items, err := ParseFeed(data, now())
	if err != nil {
		return nil, fmt.Errorf("%s: %w", url, err)
	}
	return items, nil
}

// CollectAll параллельно опрашивает ленты и отправляет новости в канал.
// Канал закрывает вызывающая сторона: CollectAll может вызываться повторно.
func CollectAll(
	ctx context.Context,
	client *http.Client,
	feeds []string,
	out chan<- Item,
	onError func(url string, err error),
) {
	var waitGroup sync.WaitGroup

	for _, feed := range feeds {
		waitGroup.Add(1)
		go func(url string) {
			defer waitGroup.Done()

			items, err := FetchFeed(ctx, client, url, time.Now)
			if err != nil {
				if onError != nil {
					onError(url, err)
				}
				return
			}

			for _, item := range items {
				// Без select горутина зависла бы навсегда, если потребитель
				// уже остановлен (например, при graceful shutdown).
				select {
				case out <- item:
				case <-ctx.Done():
					return
				}
			}
		}(feed)
	}

	waitGroup.Wait()
}
