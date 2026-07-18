package main

import (
	"encoding/xml"
	"fmt"
	"strings"
	"time"
	"unicode/utf8"
)

// Item — одна новость в том виде, в каком она попадает в NDJSON.
// Собиратель намеренно «пермиссивный»: пустые поля не отбрасываются, их
// разбирает этап очистки на Python (задание 5).
type Item struct {
	Source        string `json:"source"`
	Title         string `json:"title"`
	Link          string `json:"link"`
	Category      string `json:"category"`
	Published     string `json:"published"` // RFC3339; пусто, если дату разобрать не удалось
	TitleLength   int    `json:"title_length"`
	SummaryLength int    `json:"summary_length"`
	FetchedAt     string `json:"fetched_at"` // RFC3339
}

type rssItem struct {
	Title       string `xml:"title"`
	Link        string `xml:"link"`
	Description string `xml:"description"`
	Category    string `xml:"category"`
	PubDate     string `xml:"pubDate"`
}

type rssFeed struct {
	XMLName xml.Name `xml:"rss"`
	Channel struct {
		Title string    `xml:"title"`
		Items []rssItem `xml:"item"`
	} `xml:"channel"`
}

// pubDateLayouts — форматы даты, реально встречающиеся в RSS-лентах.
// Перебираются по порядку; первый подошедший выигрывает.
var pubDateLayouts = []string{
	time.RFC1123Z,
	time.RFC1123,
	time.RFC822Z,
	time.RFC822,
	time.RFC3339,
	"Mon, 2 Jan 2006 15:04:05 -0700",
	"Mon, 2 Jan 2006 15:04:05 MST",
	"2006-01-02 15:04:05",
}

// parsePubDate разбирает дату публикации, приводя её к UTC.
func parsePubDate(value string) (time.Time, bool) {
	value = strings.TrimSpace(value)
	if value == "" {
		return time.Time{}, false
	}
	for _, layout := range pubDateLayouts {
		if parsed, err := time.Parse(layout, value); err == nil {
			return parsed.UTC(), true
		}
	}
	return time.Time{}, false
}

// stripHTML убирает разметку из описания, оставляя только текст.
// Простой посимвольный разбор: для новостных описаний этого достаточно, а
// регулярные выражения на вложенных и битых тегах ведут себя хуже.
func stripHTML(text string) string {
	var builder strings.Builder
	depth := 0
	for _, symbol := range text {
		switch symbol {
		case '<':
			depth++
		case '>':
			if depth > 0 {
				depth--
			}
		default:
			if depth == 0 {
				builder.WriteRune(symbol)
			}
		}
	}
	// Схлопываем пробелы и переводы строк, оставшиеся от разметки.
	return strings.Join(strings.Fields(builder.String()), " ")
}

// ParseFeed разбирает XML RSS-ленты в список новостей.
// Чистая функция: не ходит в сеть и не пишет файлы, поэтому тестируется сама
// по себе.
func ParseFeed(data []byte, fetchedAt time.Time) ([]Item, error) {
	var feed rssFeed
	if err := xml.Unmarshal(data, &feed); err != nil {
		return nil, fmt.Errorf("разбор RSS: %w", err)
	}

	source := strings.TrimSpace(feed.Channel.Title)
	stamp := fetchedAt.UTC().Format(time.RFC3339)

	items := make([]Item, 0, len(feed.Channel.Items))
	for _, raw := range feed.Channel.Items {
		title := strings.TrimSpace(raw.Title)
		summary := stripHTML(raw.Description)

		item := Item{
			Source:        source,
			Title:         title,
			Link:          strings.TrimSpace(raw.Link),
			Category:      strings.TrimSpace(raw.Category),
			TitleLength:   utf8.RuneCountInString(title),
			SummaryLength: utf8.RuneCountInString(summary),
			FetchedAt:     stamp,
		}
		if published, ok := parsePubDate(raw.PubDate); ok {
			item.Published = published.Format(time.RFC3339)
		}
		items = append(items, item)
	}
	return items, nil
}
