package main

import (
	"bufio"
	"context"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"sync"
	"time"
)

// BatchWriter копит новости в памяти и сбрасывает их на диск пачками.
// Смысл — уменьшить количество операций ввода-вывода: без буферизации каждая
// новость означала бы отдельную запись в файл.
type BatchWriter struct {
	file      *os.File
	buffered  *bufio.Writer
	encoder   *json.Encoder
	batchSize int

	mu      sync.Mutex
	batch   []Item
	written int64
	batches int64
}

// NewBatchWriter создаёт файл (вместе с каталогом) и писателя с заданным
// размером пачки.
func NewBatchWriter(path string, batchSize int) (*BatchWriter, error) {
	if batchSize <= 0 {
		return nil, fmt.Errorf("размер пачки должен быть положительным, получено %d", batchSize)
	}
	if dir := filepath.Dir(path); dir != "" && dir != "." {
		if err := os.MkdirAll(dir, 0o755); err != nil {
			return nil, err
		}
	}
	file, err := os.Create(path)
	if err != nil {
		return nil, err
	}

	buffered := bufio.NewWriter(file)
	return &BatchWriter{
		file:      file,
		buffered:  buffered,
		encoder:   json.NewEncoder(buffered),
		batchSize: batchSize,
		batch:     make([]Item, 0, batchSize),
	}, nil
}

// Add кладёт новость в буфер и сбрасывает пачку, когда та заполнилась.
func (w *BatchWriter) Add(item Item) error {
	w.mu.Lock()
	w.batch = append(w.batch, item)
	full := len(w.batch) >= w.batchSize
	w.mu.Unlock()

	if full {
		return w.Flush()
	}
	return nil
}

// Flush записывает накопленное на диск. Пустой буфер — не пачка, счётчик не
// растёт и лишнего системного вызова не происходит.
func (w *BatchWriter) Flush() error {
	w.mu.Lock()
	defer w.mu.Unlock()

	if len(w.batch) == 0 {
		return nil
	}
	for _, item := range w.batch {
		if err := w.encoder.Encode(item); err != nil {
			return fmt.Errorf("сериализация новости: %w", err)
		}
	}
	if err := w.buffered.Flush(); err != nil {
		return fmt.Errorf("сброс буфера на диск: %w", err)
	}

	w.written += int64(len(w.batch))
	w.batches++
	w.batch = w.batch[:0]
	return nil
}

// Close дописывает остаток и закрывает файл.
func (w *BatchWriter) Close() error {
	flushErr := w.Flush()
	closeErr := w.file.Close()
	if flushErr != nil {
		return flushErr
	}
	return closeErr
}

// Stats возвращает число записанных новостей и число пачек.
func (w *BatchWriter) Stats() (written int64, batches int64) {
	w.mu.Lock()
	defer w.mu.Unlock()
	return w.written, w.batches
}

// Buffered показывает, сколько новостей ждёт записи.
func (w *BatchWriter) Buffered() int {
	w.mu.Lock()
	defer w.mu.Unlock()
	return len(w.batch)
}

// Run читает новости из канала и сбрасывает буфер по одному из двух условий:
// накопилось batchSize записей либо прошло flushEvery времени.
// Возвращает управление, когда канал закрыт или отменён контекст, дописав
// остаток буфера.
func (w *BatchWriter) Run(ctx context.Context, items <-chan Item, flushEvery time.Duration) error {
	if flushEvery <= 0 {
		return fmt.Errorf("интервал сброса должен быть положительным, получено %s", flushEvery)
	}
	ticker := time.NewTicker(flushEvery)
	defer ticker.Stop()

	for {
		select {
		case item, ok := <-items:
			if !ok {
				// Канал закрыт: источник иссяк, дописываем остаток.
				return w.Flush()
			}
			if err := w.Add(item); err != nil {
				return err
			}

		case <-ticker.C:
			// Данных мало, но ждать заполнения пачки бесконечно нельзя.
			if err := w.Flush(); err != nil {
				return err
			}

		case <-ctx.Done():
			// Graceful shutdown (задание 3): забираем то, что уже пришло
			// в буфер канала, и дописываем всё на диск.
			return w.drain(items)
		}
	}
}

// drainTimeout ограничивает добор данных при остановке: сборщики после отмены
// контекста тоже останавливаются, но полагаться на это нельзя — источник,
// который пишет быстрее, чем мы успеваем читать, иначе удержал бы нас в цикле
// навсегда и остановка перестала бы быть graceful.
const drainTimeout = 2 * time.Second

// drain забирает из канала уже поступившие новости, не блокируясь на ожидании
// новых, и сбрасывает всё на диск.
func (w *BatchWriter) drain(items <-chan Item) error {
	deadline := time.After(drainTimeout)
	for {
		select {
		case item, ok := <-items:
			if !ok {
				return w.Flush()
			}
			if err := w.Add(item); err != nil {
				return err
			}
		case <-deadline:
			// Добирали слишком долго: пишем то, что есть, и выходим.
			return w.Flush()
		default:
			// Канал опустел — данных больше нет.
			return w.Flush()
		}
	}
}
