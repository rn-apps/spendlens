import palette from '../../../styles/palette.css' with { loader: 'text' };

const WEB = 'apps/web/src';

/** The declarations of each `:root` rule, comments apart. */
const rules = [
  ...palette.replace(/\/\*[\s\S]*?\*\//g, '').matchAll(/:root\s*\{([^}]*)\}/g),
].map(([, body]) =>
  body
    .split(';')
    .map((line) => line.trim())
    .filter(Boolean)
    .map((line) => {
      const colon = line.indexOf(':');
      return [line.slice(0, colon), line.slice(colon + 1).trim()] as const;
    }),
);
const isMapping = (rule: (typeof rules)[number]) =>
  rule.some(([, value]) => value.startsWith('light-dark('));

/** Each palette's colours by role; a property is `--<palette>-<role>`. */
const palettes = new Map(
  rules
    .filter((rule) => !isMapping(rule))
    .map((rule) => {
      const name = rule[0][0].split('-')[2];
      const prefix = `--${name}-`;
      return [
        name,
        new Map(
          rule.map(([property, value]) => {
            if (!property.startsWith(prefix)) {
              throw new Error(`${property} is not part of ${name}`);
            }
            return [property.slice(prefix.length), value];
          }),
        ),
      ] as const;
    }),
);

const CHARTS = [2, 3, 4, 5, 6, 7].map((n) => `chart-${n}`);

/** The role each token takes. */
const ROLES: Record<string, string> = {
  '--rnf-surface-0': 'surface-0',
  '--rnf-surface-1': 'surface-1',
  '--rnf-surface-2': 'surface-2',
  '--rnf-surface-3': 'surface-3',
  '--rnf-border': 'border',
  '--rnf-border-strong': 'border-strong',
  '--rnf-text': 'text',
  '--rnf-text-muted': 'text-muted',
  '--rnf-text-subtle': 'text-subtle',
  '--rnf-accent': 'accent',
  '--rnf-focus': 'accent',
  '--rnf-accent-muted': 'accent-muted',
  '--rnf-on-accent': 'on-accent',
  '--app-accent-2-text': 'accent-2-text',
  '--app-accent-2-muted': 'accent-2-muted',
  '--app-chart-1': 'accent',
  ...Object.fromEntries(CHARTS.map((role) => [`--app-${role}`, role])),
  '--app-chart-other': 'chart-other',
};

function luminance(hex: string): number {
  const [r, g, b] = [1, 3, 5].map((at) => {
    const c = parseInt(hex.slice(at, at + 2), 16) / 255;
    return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function contrast(a: string, b: string): number {
  const [low, high] = [luminance(a), luminance(b)].sort((x, y) => x - y);
  return (high + 0.05) / (low + 0.05);
}

/** Node's file system, rooted at the workspace; there is no `@types/node`. */
async function workspace() {
  const module = 'node:fs';
  const fs = await import(/* @vite-ignore */ module);
  const { process } = globalThis as unknown as {
    process: { cwd(): string };
  };
  const path = (file: string) => `${process.cwd()}/${file}`;
  return {
    read: (file: string): string => fs.readFileSync(path(file), 'utf8'),
    list: (dir: string): string[] =>
      fs.readdirSync(path(dir), { recursive: true }),
  };
}

describe('palettes', () => {
  it('gives every palette the same roles', () => {
    const roles = [...palettes.values()].map((p) => [...p.keys()].sort());
    expect(roles.length).toBeGreaterThanOrEqual(2);
    for (const other of roles) expect(other).toEqual(roles[0]);
  });

  it.each([...palettes.keys()])('%s is readable', (name) => {
    const colour = (role: string) => {
      const value = palettes.get(name)?.get(role) ?? '';
      expect(value, role).toMatch(/^#[0-9a-fA-F]{6}$/);
      return value;
    };
    const reaches = (ratio: number, roles: string[], grounds: string[]) => {
      for (const role of roles) {
        for (const ground of grounds) {
          expect(
            contrast(colour(role), colour(ground)),
            `${role} on ${ground}`,
          ).toBeGreaterThanOrEqual(ratio);
        }
      }
    };
    reaches(
      4.5,
      ['text', 'text-muted', 'text-subtle', 'accent', 'accent-2-text'],
      ['surface-0', 'surface-1'],
    );
    reaches(4.5, ['on-accent'], ['accent']);
    reaches(4.5, ['accent-2-text'], ['accent-2-muted']);
    reaches(4.5, ['accent'], ['accent-muted']);
    reaches(4.5, ['text-subtle', 'text-muted', 'accent'], ['surface-3']);
    reaches(4.5, ['text-subtle', 'text-muted'], ['surface-2']);
    reaches(
      3,
      ['accent', 'border-strong', ...CHARTS, 'chart-other'],
      ['surface-1'],
    );
  });

  it('each tint is its base over the card', () => {
    const channels = (hex: string) =>
      [1, 3, 5].map((at) => parseInt(hex.slice(at, at + 2), 16));
    for (const [name, palette] of palettes) {
      const card = channels(palette.get('surface-1') ?? '');
      for (const [tint, base, share] of [
        ['accent-muted', 'accent', 0.16],
        ['accent-2-muted', 'accent-2', 0.18],
      ] as const) {
        const expected = channels(palette.get(base) ?? '').map((c, i) =>
          Math.round(c * share + card[i] * (1 - share)),
        );
        expect(channels(palette.get(tint) ?? ''), `${name} ${tint}`).toEqual(
          expected,
        );
      }
    }
  });

  it('maps every token to one light and one dark palette', () => {
    const lights = new Set<string>();
    const darks = new Set<string>();
    const mapped = rules.filter(isMapping).flatMap((rule) =>
      rule.map(([token, value]) => {
        const match =
          /^light-dark\(\s*var\(--([a-z]+)-([a-z0-9-]+)\),\s*var\(--([a-z]+)-([a-z0-9-]+)\)\s*\)$/.exec(
            value,
          );
        expect(match, token).not.toBeNull();
        const [, light, role, dark, darkRole] = match ?? [];
        expect(darkRole, token).toBe(role);
        lights.add(light);
        darks.add(dark);
        return [token, role] as const;
      }),
    );
    expect(Object.fromEntries(mapped)).toEqual(ROLES);
    expect(mapped).toHaveLength(Object.keys(ROLES).length);
    for (const names of [lights, darks]) {
      expect(names.size).toBe(1);
      expect([...palettes.keys()]).toContain([...names][0]);
    }
  });

  it('the app loads the palette after the kit', async () => {
    const styles = (await workspace()).read(`${WEB}/styles.scss`);
    const imports = [...styles.matchAll(/@import\s+'([^']+)'/g)].map(
      ([, path]) => path,
    );
    const kit = imports.map((path) => path.startsWith('@rn-forge/ng-tailwind'));
    expect(kit).toContain(true);
    expect(imports.indexOf('./styles/palette.css')).toBeGreaterThan(
      kit.lastIndexOf(true),
    );
  });

  it('no other file sets a colour', async () => {
    const { read, list } = await workspace();
    const files = list(WEB).filter(
      (file) =>
        /\.(css|scss|html|ts)$/.test(file) &&
        file !== 'styles/palette.css' &&
        !file.startsWith('app/api/client/') &&
        !file.endsWith('.spec.ts'),
    );
    expect(files).toContain('styles.scss');
    const literal =
      /#(?:[0-9a-f]{8}|[0-9a-f]{6}|[0-9a-f]{3,4})(?![\w-])|\b(?:rgba?|hsla?|oklch)\(/gi;
    const found = files.flatMap((file) =>
      [...read(`${WEB}/${file}`).matchAll(literal)].map(
        ([match]) => `${file}: ${match}`,
      ),
    );
    expect(found).toEqual([]);
  });
});
