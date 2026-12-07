# context-kit logo

The markdown `#` drawn as nine rooms, one for each home in `/setup`'s table, with the newest fact placed in the last room.

- `light/` is for light backgrounds and `dark/` is for dark ones. Both have transparent backgrounds.
- `logo.svg` is the mark with the wordmark. The text is outlined, so it needs no font.
- `mark.svg` is the mark alone. `mark-16.png`, `mark-32.png` and `mark-64.png` use heavier lines so they stay clear at small sizes.
- `icon/` has the mark on the dark ground: `favicon.ico` holds 16, 32 and 64 px, and `avatar-500.png` is for the GitHub repo or org avatar.

Colors: lines `#c9d1d9` on dark and `#1f2328` on light. The square is `#f0b72f` on dark and `#bf8700` on light. The wordmark is JetBrains Mono Bold (SIL Open Font License).

To have GitHub pick the right version for each reader's theme, put this at the top of the repo README:

```html
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/logo/dark/logo.svg">
  <img alt="context-kit" src="assets/logo/light/logo.svg" width="420">
</picture>
```
