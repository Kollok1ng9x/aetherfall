# Example mod

A minimal Aetherfall mod. It does two things:

- `enemies.json` **adds** a new tier-1 enemy, the Moss Sprite
  (fast, fragile, poisons on hit). Unknown enemy keys render with a
  diamond sprite / initial glyph, so no art is needed.
- `items.json` **replaces** the `health_potion` entry, raising its
  heal from 15 to 20. Replacement is per entry, not per field, so
  the entry repeats every field.

Everything else falls back to the bundled `data/` files.

## Try it

From the repository root:

```sh
# Check the mod first (exit code 0 = valid):
python -m aetherfall.main --validate-data mods/example
# or, once installed:  aetherfall --validate-data mods/example

# Play with it:
aetherfall --data-dir mods/example --seed 1234
```

See [docs/MODDING.md](../../docs/MODDING.md) for the full format.
