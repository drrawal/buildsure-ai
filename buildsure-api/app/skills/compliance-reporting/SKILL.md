---
name: compliance-reporting
description: Builds reports from recorded findings, sources and decisions.
uses: app.reports.builder:build
---

# Compliance reporting

Use when a person asks for a report.

## Input and output
A report type and a project or submittal. Returns sections that are exported as PDF, Excel, CSV or JSON.

## Rules
- Only recorded data. Nothing is summarized or completed by a model.
- Every compliance row names its source document, revision and page.
- Reports state that rules without expert approval are provisional.
