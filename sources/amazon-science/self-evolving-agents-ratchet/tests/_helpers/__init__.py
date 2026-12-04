# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0
"""Test-only helpers: offline-deterministic LLM + Embedder fakes.

Production has a single backend (Bedrock). Tests inject these fakes
via constructor DI so they don't need the network.
"""
