package main

import (
	"context"
	"net/http"
	"net/http/httptest"
	"sync"
	"testing"
	"time"
)

// newFeedServer поднимает локальный RSS-сервер: тесты не зависят от интернета.
func newFeedServer(t *testing.T, body string, status int) *httptest.Server {
	t.Helper()
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Header.Get("User-Agent") == "" {
			t.Error("сборщик не представился User-Agent")
		}
		w.Header().Set("Content-Type", "application/rss+xml")
		w.WriteHeader(status)
		if _, err := w.Write([]byte(body)); err != nil {
			t.Errorf("запись ответа: %v", err)
		}
	}))
	t.Cleanup(server.Close)
	return server
}

func fixedNow() time.Time { return fetchedAt }

func TestFetchFeed(t *testing.T) {
	server := newFeedServer(t, sampleFeed, http.StatusOK)

	items, err := FetchFeed(context.Background(), server.Client(), server.URL, fixedNow)
	if err != nil {
		t.Fatalf("FetchFeed() ошибка: %v", err)
	}
	if len(items) != 2 {
		t.Fatalf("получено %d новостей, ожидалось 2", len(items))
	}
	if items[0].Source != "Тестовая лента" {
		t.Errorf("source = %q", items[0].Source)
	}
}

func TestFetchFeedErrors(t *testing.T) {
	t.Run("статус 404", func(t *testing.T) {
		server := newFeedServer(t, "not found", http.StatusNotFound)
		if _, err := FetchFeed(context.Background(), server.Client(), server.URL, fixedNow); err == nil {
			t.Error("ожидалась ошибка на статусе 404")
		}
	})

	t.Run("не xml в теле", func(t *testing.T) {
		server := newFeedServer(t, "совсем не лента", http.StatusOK)
		if _, err := FetchFeed(context.Background(), server.Client(), server.URL, fixedNow); err == nil {
			t.Error("ожидалась ошибка разбора")
		}
	})

	t.Run("недоступный хост", func(t *testing.T) {
		// Порт 1 гарантированно никто не слушает.
		_, err := FetchFeed(context.Background(), http.DefaultClient, "http://127.0.0.1:1/rss", fixedNow)
		if err == nil {
			t.Error("ожидалась ошибка подключения")
		}
	})

	t.Run("отменённый контекст", func(t *testing.T) {
		server := newFeedServer(t, sampleFeed, http.StatusOK)
		ctx, cancel := context.WithCancel(context.Background())
		cancel()
		if _, err := FetchFeed(ctx, server.Client(), server.URL, fixedNow); err == nil {
			t.Error("ожидалась ошибка на отменённом контексте")
		}
	})
}

func TestCollectAll(t *testing.T) {
	first := newFeedServer(t, sampleFeed, http.StatusOK)
	second := newFeedServer(t, sampleFeed, http.StatusOK)

	items := make(chan Item, 16)
	go func() {
		CollectAll(context.Background(), http.DefaultClient,
			[]string{first.URL, second.URL}, items, nil)
		close(items)
	}()

	count := 0
	for range items {
		count++
	}
	if count != 4 {
		t.Errorf("собрано %d новостей, ожидалось 4 (две ленты по две)", count)
	}
}

func TestCollectAllReportsFailuresAndKeepsGoing(t *testing.T) {
	good := newFeedServer(t, sampleFeed, http.StatusOK)
	bad := newFeedServer(t, "сломано", http.StatusInternalServerError)

	var mu sync.Mutex
	var failed []string

	items := make(chan Item, 16)
	go func() {
		CollectAll(context.Background(), http.DefaultClient,
			[]string{good.URL, bad.URL}, items,
			func(url string, err error) {
				mu.Lock()
				defer mu.Unlock()
				failed = append(failed, url)
			})
		close(items)
	}()

	count := 0
	for range items {
		count++
	}

	if count != 2 {
		t.Errorf("собрано %d новостей, рабочая лента должна была дать 2", count)
	}
	mu.Lock()
	defer mu.Unlock()
	if len(failed) != 1 || failed[0] != bad.URL {
		t.Errorf("об ошибке не сообщили корректно: %v", failed)
	}
}

func TestCollectAllStopsOnContextCancel(t *testing.T) {
	// Потребитель не читает канал. Без select по ctx.Done горутины
	// заблокировались бы на отправке навсегда.
	server := newFeedServer(t, sampleFeed, http.StatusOK)

	ctx, cancel := context.WithCancel(context.Background())
	items := make(chan Item) // без буфера: отправка сразу блокируется

	done := make(chan struct{})
	go func() {
		CollectAll(ctx, http.DefaultClient, []string{server.URL}, items, nil)
		close(done)
	}()

	cancel()

	select {
	case <-done:
		// CollectAll вышел, как и требуется.
	case <-time.After(5 * time.Second):
		t.Fatal("CollectAll завис после отмены контекста")
	}
}
