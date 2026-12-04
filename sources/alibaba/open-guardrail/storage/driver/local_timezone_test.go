package driver

import (
	"strings"
	"testing"
)

func TestLocalTimezoneRejectsInvalidDeploymentZone(t *testing.T) {
	t.Setenv("TZ", "Invalid/Guardrail_Zone")
	_, err := LocalTimezone()
	if err == nil || !strings.Contains(err.Error(), "Invalid/Guardrail_Zone") {
		t.Fatalf("invalid deployment timezone was not diagnosed: %v", err)
	}
}
