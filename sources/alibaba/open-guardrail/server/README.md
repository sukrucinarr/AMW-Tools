# Server composition API

Status: planned. This directory contains design only; there is no public Go server
API yet. The current executable calls `internal/bootstrap.Serve`.

This package may let a separate Go module compose a distribution with additional
providers. Its public configuration and provider options must assemble the same application,
storage, HTTP handlers, migrations and UI as the standard distribution.

The API owns validated startup, provider selection, readiness, cancellation and
shutdown. Configuration supplied by an external provider must receive the same
validation as file-based configuration. Optional provider login routes and
callbacks must coexist with the standard management API.

The current standalone service has direct management access and no local login,
password or administrator bootstrap. A future authenticated provider must not
silently change the default mode. This server composition API is not implemented.

Public signatures use public configuration and extension types. Keep database
connections, application services and provider clients behind the facade.
Start with the first working provider and an external-module consumer test before
committing to API signatures. See the [repository layout](../docs/extensions.md).
