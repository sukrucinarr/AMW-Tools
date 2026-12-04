# Identity provider boundary

Status: planned. This directory does not yet define a Go interface.

The current standalone service has direct management access and no local
password, session or administrator bootstrap. A future provider may represent a
verified human or machine actor and authenticated attributes without requiring
a local user record. This interface is not implemented.

Define who verifies credentials, how delegated identity is represented and which
attributes are trusted. HTTP credential extraction and provider-specific login
callbacks belong to adapters; the core receives a verified actor.

Provider failures and request cancellation need distinct, explicit behavior.
Introduce the contract with a synthetic external provider through the planned
public server entrypoint; the default direct-access mode must remain explicit.
