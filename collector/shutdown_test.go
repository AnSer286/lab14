package main

import (
	"context"
	"path/filepath"
	"testing"
	"time"
)

// Задание 3: при остановке сборщик обязан дописать уже полученные новости,
// а не бросить их в памяти.

func TestRunDrainsChannelOnCancel(t *testing.T) {
	path := filepath.Join(t.TempDir(), "out.ndjson")
	// Пачка заведомо больше числа записей: без корректного завершения
	// на диск не попало бы ничего.
	writer, err := NewBatchWriter(path, 1000)
	if err != nil {
		t.Fatalf("NewBatchWriter() ошибка: %v", err)
	}
	defer writer.Close()

	items := make(chan Item, 10)
	for _, title := range []string{"первая", "вторая", "третья", "четвёртая", "пятая"} {
		items <- newItem(title)
	}

	ctx, cancel := context.WithCancel(context.Background())
	cancel() // сигнал пришёл: канал ещё не закрыт, но данные уже в буфере

	if err := writer.Run(ctx, items, time.Hour); err != nil {
		t.Fatalf("Run() ошибка: %v", err)
	}

	got := readItems(t, path)
	if len(got) != 5 {
		t.Fatalf("после остановки на диске %d новостей, ожидалось 5 — часть потеряна", len(got))
	}
	titles := map[string]bool{}
	for _, item := range got {
		titles[item.Title] = true
	}
	for _, title := range []string{"первая", "вторая", "третья", "четвёртая", "пятая"} {
		if !titles[title] {
			t.Errorf("новость %q потеряна при остановке", title)
		}
	}
}

func TestRunFlushesPendingBatchOnCancel(t *testing.T) {
	path := filepath.Join(t.TempDir(), "out.ndjson")
	writer, err := NewBatchWriter(path, 1000)
	if err != nil {
		t.Fatalf("NewBatchWriter() ошибка: %v", err)
	}
	defer writer.Close()

	// Новость уже лежит во внутреннем буфере писателя, канал пуст.
	if err := writer.Add(newItem("в буфере")); err != nil {
		t.Fatalf("Add() ошибка: %v", err)
	}

	ctx, cancel := context.WithCancel(context.Background())
	cancel()

	items := make(chan Item) // открыт и пуст
	if err := writer.Run(ctx, items, time.Hour); err != nil {
		t.Fatalf("Run() ошибка: %v", err)
	}

	got := readItems(t, path)
	if len(got) != 1 || got[0].Title != "в буфере" {
		t.Errorf("остаток буфера не дописан при остановке: %+v", got)
	}
}

func TestRunDoesNotBlockWhenProducerKeepsSending(t *testing.T) {
	// Отмена контекста не должна приводить к зависанию, даже если источник
	// продолжает слать данные.
	path := filepath.Join(t.TempDir(), "out.ndjson")
	writer, err := NewBatchWriter(path, 2)
	if err != nil {
		t.Fatalf("NewBatchWriter() ошибка: %v", err)
	}
	defer writer.Close()

	items := make(chan Item, 4)
	producerStop := make(chan struct{})
	go func() {
		for {
			select {
			case <-producerStop:
				return
			case items <- newItem("поток"):
			}
		}
	}()
	defer close(producerStop)

	ctx, cancel := context.WithCancel(context.Background())
	cancel()

	done := make(chan error, 1)
	go func() { done <- writer.Run(ctx, items, time.Hour) }()

	select {
	case err := <-done:
		if err != nil {
			t.Fatalf("Run() ошибка: %v", err)
		}
	case <-time.After(5 * time.Second):
		t.Fatal("Run() завис после отмены контекста")
	}
}
