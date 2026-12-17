# Diagrams

PNG renders of every mermaid diagram in [`../architecture.md`](../architecture.md).
**Generated — do not edit by hand.** The markdown is the source; GitHub renders the
mermaid inline, so these images are for slides, printing, and anywhere mermaid is not
supported.

| Image | Section |
| --- | --- |
| `architecture-1.png` | 1. The whole system |
| `architecture-2.png` | 2. Processes and data stores |
| `architecture-3.png` | 3. Identity: how someone becomes a user |
| `architecture-4.png` | 4. The three LTI flows |
| `architecture-5.png` | 5. Answering a question |
| `architecture-6.png` | 6.1 Authoring a question — the status lifecycle |
| `architecture-7.png` | 6.1 Authoring a question — the editing path |
| `architecture-8.png` | 6.2 Setting up an activity, then a class using it |
| `architecture-9.png` | 6.3 A student's session |
| `architecture-10.png` | 6.4 Development and release |
| `architecture-11.png` | 7. Data model |
| `architecture-12.png` | 9. Trust boundaries |

The numbering follows the order the diagrams appear in the document, so adding one
renumbers every image after it. Update the table when that happens.

## Regenerating

```bash
cd docs
npm ci
npx puppeteer browsers install chrome   # once; mermaid-cli renders in headless Chrome
npm run diagrams
```
