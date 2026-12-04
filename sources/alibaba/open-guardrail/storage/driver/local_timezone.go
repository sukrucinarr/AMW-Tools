package driver

import (
	"fmt"
	"os"
	"time"
)

// LocalTimezone validates an explicitly configured process timezone. An empty
// TZ leaves time.Local under the operating system's control.
func LocalTimezone() (string, error) {
	zone := os.Getenv("TZ")
	if zone == "" {
		return "", nil
	}
	if _, err := time.LoadLocation(zone); err != nil {
		return "", fmt.Errorf("invalid local timezone %q: %w", zone, err)
	}
	return zone, nil
}
