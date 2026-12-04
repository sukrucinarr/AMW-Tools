# README Template for Agentic AI Security Starter Kit

Use this template for all module READMEs to ensure consistent structure.

---

## Template

```markdown
# [Module Name]

[One sentence: what this component does]

**Threats addressed:** [Threat 1], [Threat 2], [Threat 3]

> **Starting point, not production-ready.** [One sentence about what production would add.]

---

## Files

| File | Purpose |
|------|---------|
| `example.py` | Brief description |

---

## Quick Start

```bash
# Minimal commands to see it work
```

---

## What It Does

[Brief intro paragraph if needed]

### [Approach/Mitigation 1]

[Explanation]

### [Approach/Mitigation 2]

[Explanation]

<!-- Subsections optional - use when multiple approaches exist -->
<!-- For single-approach modules, just use prose -->

---

## Configuration

[How to customize - keep brief]

---

## Integration

[How to connect with other modules - 1-2 code examples max]

---

## Related

- [Module](../module/) - Brief relationship description
```

---

## Section Guidelines

### Title
- Format: `# Module Name` (no number prefix)
- One-sentence description immediately after

### Threats Addressed
- Use generic threat names, not OWASP codes
- Common threats: Prompt Injection, Tool Misuse, Privilege Escalation, Data Exfiltration, Credential Exposure, Behavioral Drift, Agent Proliferation

### Caveat Block
- Always include the "Starting point, not production-ready" blockquote
- Add one sentence about what production would require

### Files Table
- List all significant files in the directory
- Skip auto-generated files (.pyc, __pycache__, etc.)
- Format: `**filename**` | description

### Quick Start
- 3-5 commands maximum
- Should produce visible output
- Include any prerequisites inline if critical

### What It Does
- Can have subsections for multiple mitigation approaches
- Keep each subsection focused (2-3 paragraphs max)
- Include code examples where helpful

### Configuration
- Brief - point to config files
- Show 1-2 customization examples

### Integration
- How to use with other starter kit modules
- 1-2 code snippets max

### Related
- Links to related modules
- One-line description of relationship
