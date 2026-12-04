package storage

import (
	"fmt"
	"time"
)

// Database drivers return native date/time columns as time.Time. The domain
// and API retain Unix seconds, so conversion happens only at repository reads.
type unixSecondScanner struct{ dst *int64 }

func scanUnixSeconds(dst *int64) *unixSecondScanner { return &unixSecondScanner{dst: dst} }

func (s *unixSecondScanner) Scan(value any) error {
	instant, ok := value.(time.Time)
	if !ok {
		return fmt.Errorf("expected date/time value, got %T", value)
	}
	*s.dst = instant.Unix()
	return nil
}

type nullUnixSecond struct {
	Int64 int64
	Valid bool
}

func (s *nullUnixSecond) Scan(value any) error {
	if value == nil {
		s.Valid = false
		s.Int64 = 0
		return nil
	}
	if err := scanUnixSeconds(&s.Int64).Scan(value); err != nil {
		return err
	}
	s.Valid = true
	return nil
}

type optionalUnixSecondScanner struct{ dst **int64 }

func scanOptionalUnixSeconds(dst **int64) *optionalUnixSecondScanner {
	return &optionalUnixSecondScanner{dst: dst}
}

func (s *optionalUnixSecondScanner) Scan(value any) error {
	if value == nil {
		*s.dst = nil
		return nil
	}
	var seconds int64
	if err := scanUnixSeconds(&seconds).Scan(value); err != nil {
		return err
	}
	*s.dst = &seconds
	return nil
}
