package main

import (
	"bufio"
	"context"
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func newItem(title string) Item {
	return Item{
		Source:      "Тестовая лента",
		Title:       title,
		Link:        "https://example.org/" + title,
		TitleLength: len([]rune(title)),
		FetchedAt:   fetchedAt.Format(time.RFC3339),
	}
}

// readItems читает NDJSON-файл обратно в список новостей.
func readItems(t *testing.T, path string) []Item {
	t.Helper()
	file, err := os.Open(path)
	if err != nil {
		t.Fatalf("открытие %s: %v", path, err)
	}
	defer file.Close()

	var items []Item
	scanner := bufio.NewScanner(file)
	for scanner.Scan() {
		line := strings.TrimSpace(scanner.Text())
		if line == "" {
			continue
		}
		var item Item
		if err := json.Unmarshal([]byte(line), &item); err != nil {
			t.Fatalf("строка не является JSON: %q (%v)", line, err)
		}
		items = append(items, item)
	}
	if err := scanner.Err(); err != nil {
		t.Fatalf("чтение файла: %v", err)
	}
	return items
}

func TestNewBatchWriterValidatesBatchSize(t *testing.T) {
	path := filepath.Join(t.TempDir(), "out.ndjson")
	for _, size := range []int{0, -1} {
		if _, err := NewBatchWriter(path, size); err == nil {
			t.Errorf("размер пачки %d должен быть отвергнут", size)
		}
	}
}

func TestNewBatchWriterCreatesDirectory(t *testing.T) {
	path := filepath.Join(t.TempDir(), "вложенный", "каталог", "out.ndjson")
	writer, err := NewBatchWriter(path, 10)
	if err != nil {
		t.Fatalf("NewBatchWriter() ошибка: %v", err)
	}
	if err := writer.Close(); err != nil {
		t.Fatalf("Close() ошибка: %v", err)
	}
	if _, err := os.Stat(path); err != nil {
		t.Errorf("файл не создан: %v", err)
	}
}

func TestAddBuffersUntilBatchIsFull(t *testing.T) {
	path := filepath.Join(t.TempDir(), "out.ndjson")
	writer, err := NewBatchWriter(path, 3)
	if err != nil {
		t.Fatalf("NewBatchWriter() ошибка: %v", err)
	}
	defer writer.Close()

	// Две записи — пачка не заполнена, на диск ничего не ушло.
	for _, title := range []string{"первая", "вторая"} {
		if err := writer.Add(newItem(title)); err != nil {
			t.Fatalf("Add() ошибка: %v", err)
		}
	}
	if got := writer.Buffered(); got != 2 {
		t.Errorf("в буфере %d записей, ожидалось 2", got)
	}
	if items := readItems(t, path); len(items) != 0 {
		t.Errorf("на диск ушло %d записей раньше времени", len(items))
	}
	if written, batches := writer.Stats(); written != 0 || batches != 0 {
		t.Errorf("счётчики = (%d, %d), ожидалось (0, 0)", written, batches)
	}

	// Третья заполняет пачку — она уходит на диск целиком.
	if err := writer.Add(newItem("третья")); err != nil {
		t.Fatalf("Add() ошибка: %v", err)
	}
	if got := writer.Buffered(); got != 0 {
		t.Errorf("после сброса в буфере осталось %d записей", got)
	}
	items := readItems(t, path)
	if len(items) != 3 {
		t.Fatalf("на диске %d записей, ожидалось 3", len(items))
	}
	if items[0].Title != "первая" || items[2].Title != "третья" {
		t.Errorf("порядок записей нарушен: %+v", items)
	}
	written, batches := writer.Stats()
	if written != 3 || batches != 1 {
		t.Errorf("счётчики = (%d, %d), ожидалось (3, 1)", written, batches)
	}
}

func TestFlushWritesRemainderAndIsIdempotent(t *testing.T) {
	path := filepath.Join(t.TempDir(), "out.ndjson")
	writer, err := NewBatchWriter(path, 100)
	if err != nil {
		t.Fatalf("NewBatchWriter() ошибка: %v", err)
	}
	defer writer.Close()

	if err := writer.Add(newItem("остаток")); err != nil {
		t.Fatalf("Add() ошибка: %v", err)
	}
	if err := writer.Flush(); err != nil {
		t.Fatalf("Flush() ошибка: %v", err)
	}
	if items := readItems(t, path); len(items) != 1 {
		t.Fatalf("на диске %d записей, ожидалась 1", len(items))
	}

	// Повторный сброс пустого буфера ничего не пишет и не считается пачкой.
	if err := writer.Flush(); err != nil {
		t.Fatalf("повторный Flush() ошибка: %v", err)
	}
	written, batches := writer.Stats()
	if written != 1 || batches != 1 {
		t.Errorf("счётчики = (%d, %d), ожидалось (1, 1)", written, batches)
	}
}

func TestCloseWritesRemainder(t *testing.T) {
	path := filepath.Join(t.TempDir(), "out.ndjson")
	writer, err := NewBatchWriter(path, 100)
	if err != nil {
		t.Fatalf("NewBatchWriter() ошибка: %v", err)
	}
	if err := writer.Add(newItem("недописанная")); err != nil {
		t.Fatalf("Add() ошибка: %v", err)
	}
	if err := writer.Close(); err != nil {
		t.Fatalf("Close() ошибка: %v", err)
	}

	items := readItems(t, path)
	if len(items) != 1 || items[0].Title != "недописанная" {
		t.Errorf("Close() потерял остаток буфера: %+v", items)
	}
}

func TestRunFlushesEverythingWhenChannelCloses(t *testing.T) {
	path := filepath.Join(t.TempDir(), "out.ndjson")
	writer, err := NewBatchWriter(path, 4)
	if err != nil {
		t.Fatalf("NewBatchWriter() ошибка: %v", err)
	}
	defer writer.Close()

	items := make(chan Item, 10)
	for i := 0; i < 10; i++ {
		items <- newItem(string(rune('a' + i)))
	}
	close(items)

	if err := writer.Run(context.Background(), items, time.Hour); err != nil {
		t.Fatalf("Run() ошибка: %v", err)
	}

	// 10 записей при пачке 4: две полные пачки и остаток.
	if got := readItems(t, path); len(got) != 10 {
		t.Errorf("записано %d новостей, ожидалось 10", len(got))
	}
	written, batches := writer.Stats()
	if written != 10 {
		t.Errorf("счётчик записей = %d, ожидалось 10", written)
	}
	if batches != 3 {
		t.Errorf("пачек = %d, ожидалось 3 (4 + 4 + 2)", batches)
	}
}

func TestRunFlushesByTimer(t *testing.T) {
	path := filepath.Join(t.TempDir(), "out.ndjson")
	// Пачка большая — сработать может только таймер.
	writer, err := NewBatchWriter(path, 1000)
	if err != nil {
		t.Fatalf("NewBatchWriter() ошибка: %v", err)
	}
	defer writer.Close()

	items := make(chan Item)
	done := make(chan error, 1)
	go func() {
		done <- writer.Run(context.Background(), items, 50*time.Millisecond)
	}()

	items <- newItem("по таймеру")

	deadline := time.After(3 * time.Second)
	for {
		if written, _ := writer.Stats(); written == 1 {
			break
		}
		select {
		case <-deadline:
			t.Fatal("таймер так и не сбросил буфер на диск")
		case <-time.After(20 * time.Millisecond):
		}
	}

	close(items)
	if err := <-done; err != nil {
		t.Fatalf("Run() ошибка: %v", err)
	}
	if got := readItems(t, path); len(got) != 1 {
		t.Errorf("на диске %d записей, ожидалась 1", len(got))
	}
}

func TestRunRejectsNonPositiveInterval(t *testing.T) {
	path := filepath.Join(t.TempDir(), "out.ndjson")
	writer, err := NewBatchWriter(path, 10)
	if err != nil {
		t.Fatalf("NewBatchWriter() ошибка: %v", err)
	}
	defer writer.Close()

	items := make(chan Item)
	close(items)
	if err := writer.Run(context.Background(), items, 0); err == nil {
		t.Error("нулевой интервал сброса должен быть отвергнут")
	}
}
