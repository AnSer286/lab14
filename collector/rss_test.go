package main

import (
	"strings"
	"testing"
	"time"
)

const sampleFeed = `<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
  <channel>
    <title>Тестовая лента</title>
    <item>
      <title>  Первая новость  </title>
      <link> https://example.org/news/1 </link>
      <description><![CDATA[<p>Короткий <b>текст</b> новости</p>]]></description>
      <category>Политика</category>
      <pubDate>Mon, 02 Jan 2006 15:04:05 +0300</pubDate>
    </item>
    <item>
      <title>Вторая новость</title>
      <link>https://example.org/news/2</link>
      <description>Просто текст</description>
      <category>Экономика</category>
      <pubDate>дата не по формату</pubDate>
    </item>
  </channel>
</rss>`

var fetchedAt = time.Date(2026, 7, 19, 10, 0, 0, 0, time.UTC)

func TestParseFeed(t *testing.T) {
	items, err := ParseFeed([]byte(sampleFeed), fetchedAt)
	if err != nil {
		t.Fatalf("ParseFeed() ошибка: %v", err)
	}
	if len(items) != 2 {
		t.Fatalf("получено %d новостей, ожидалось 2", len(items))
	}

	first := items[0]
	if first.Source != "Тестовая лента" {
		t.Errorf("source = %q", first.Source)
	}
	if first.Title != "Первая новость" {
		t.Errorf("title = %q, пробелы должны обрезаться", first.Title)
	}
	if first.Link != "https://example.org/news/1" {
		t.Errorf("link = %q, пробелы должны обрезаться", first.Link)
	}
	if first.Category != "Политика" {
		t.Errorf("category = %q", first.Category)
	}
	// Длина считается в символах, а не в байтах: кириллица занимает 2 байта.
	if first.TitleLength != 14 {
		t.Errorf("title_length = %d, ожидалось 14 символов", first.TitleLength)
	}
	if first.FetchedAt != "2026-07-19T10:00:00Z" {
		t.Errorf("fetched_at = %q", first.FetchedAt)
	}
	// +03:00 приводится к UTC.
	if first.Published != "2006-01-02T12:04:05Z" {
		t.Errorf("published = %q, ожидалось приведение к UTC", first.Published)
	}
	// Теги вырезаны, текст остался.
	if strings.Contains(first.Title, "<") || first.SummaryLength == 0 {
		t.Errorf("summary_length = %d", first.SummaryLength)
	}

	second := items[1]
	if second.Published != "" {
		t.Errorf("неразобранная дата должна давать пустую строку, получено %q", second.Published)
	}
}

func TestParseFeedErrors(t *testing.T) {
	tests := []struct {
		name string
		body string
	}{
		{"битый xml", `<rss><channel><title>x</title>`},
		{"не rss", `<atom><entry/></atom>`},
		{"пустая строка", ``},
		{"обычный текст", `совсем не xml`},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			if _, err := ParseFeed([]byte(tt.body), fetchedAt); err == nil {
				t.Error("ожидалась ошибка разбора")
			}
		})
	}
}

func TestParseFeedEmptyChannel(t *testing.T) {
	body := `<rss version="2.0"><channel><title>Пусто</title></channel></rss>`
	items, err := ParseFeed([]byte(body), fetchedAt)
	if err != nil {
		t.Fatalf("пустая лента не должна быть ошибкой: %v", err)
	}
	if len(items) != 0 {
		t.Errorf("получено %d новостей, ожидалось 0", len(items))
	}
}

func TestParseFeedKeepsIncompleteItems(t *testing.T) {
	// Сборщик пермиссивный: неполные записи доходят до Python, где их
	// разбирает этап очистки (задание 5).
	body := `<rss version="2.0"><channel><title>Лента</title>
	  <item><title>Без ссылки</title></item>
	  <item><link>https://example.org/x</link></item>
	</channel></rss>`

	items, err := ParseFeed([]byte(body), fetchedAt)
	if err != nil {
		t.Fatalf("ParseFeed() ошибка: %v", err)
	}
	if len(items) != 2 {
		t.Fatalf("получено %d новостей, ожидалось 2", len(items))
	}
	if items[0].Link != "" {
		t.Error("ссылка должна остаться пустой, а не выдуманной")
	}
	if items[1].Title != "" || items[1].TitleLength != 0 {
		t.Error("пустой заголовок должен давать нулевую длину")
	}
}

func TestParsePubDate(t *testing.T) {
	tests := []struct {
		name  string
		value string
		want  string
		ok    bool
	}{
		{"rfc1123z", "Mon, 02 Jan 2006 15:04:05 +0300", "2006-01-02T12:04:05Z", true},
		{"rfc1123 utc", "Mon, 02 Jan 2006 15:04:05 UTC", "2006-01-02T15:04:05Z", true},
		{"однозначный день", "Mon, 2 Jan 2006 15:04:05 +0000", "2006-01-02T15:04:05Z", true},
		{"rfc3339", "2006-01-02T15:04:05Z", "2006-01-02T15:04:05Z", true},
		{"простой формат", "2006-01-02 15:04:05", "2006-01-02T15:04:05Z", true},
		{"с пробелами", "  2006-01-02 15:04:05  ", "2006-01-02T15:04:05Z", true},
		{"пусто", "", "", false},
		{"мусор", "вчера вечером", "", false},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			parsed, ok := parsePubDate(tt.value)
			if ok != tt.ok {
				t.Fatalf("ok = %v, ожидалось %v", ok, tt.ok)
			}
			if !ok {
				return
			}
			if got := parsed.Format(time.RFC3339); got != tt.want {
				t.Errorf("получено %s, ожидалось %s", got, tt.want)
			}
		})
	}
}

func TestStripHTML(t *testing.T) {
	tests := []struct {
		name string
		in   string
		want string
	}{
		{"простой тег", "<p>текст</p>", "текст"},
		{"вложенные теги", "<div><b>жирный</b> и <i>курсив</i></div>", "жирный и курсив"},
		{"без тегов", "просто текст", "просто текст"},
		{"схлопывание пробелов", "<p>много\n\n  пробелов</p>", "много пробелов"},
		{"пусто", "", ""},
		{"только теги", "<br/><hr/>", ""},
		{"незакрытый тег", "<p>текст", "текст"},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			if got := stripHTML(tt.in); got != tt.want {
				t.Errorf("stripHTML(%q) = %q, ожидалось %q", tt.in, got, tt.want)
			}
		})
	}
}
