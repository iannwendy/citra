import { defineConfig, type Plugin } from 'vite';
import react from '@vitejs/plugin-react';
import { createHash } from 'node:crypto';
import { existsSync, readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { dirname, resolve as resolvePath } from 'node:path';
import { fileURLToPath, URL } from 'node:url';

const nodeRequire = createRequire(import.meta.url);

const defaultApiTarget = existsSync('/.dockerenv')
  ? 'http://api:8000'
  : 'http://127.0.0.1:8000';

/**
 * Conflict Resolution #4 ([THEME-03] + [PERF-04] + CSP):
 * Keeps `/theme-init.js` as a strict CSP-safe external script (zero brittle
 * inline SHA-256 hashes) while emitting a content-hashed `/assets/theme-init.<hash>.js`
 * copy in production builds so Nginx serves it with `Cache-Control: immutable`.
 */
function hashedThemeInitPlugin(): Plugin {
  let hashedPath: string | null = null;
  const publicScriptPath = resolvePath(
    fileURLToPath(new URL('.', import.meta.url)),
    'public/theme-init.js',
  );

  return {
    name: 'citra-hashed-theme-init',
    apply: 'build',
    buildStart() {
      if (!existsSync(publicScriptPath)) return;
      const source = readFileSync(publicScriptPath, 'utf-8');
      const hash = createHash('sha256').update(source).digest('hex').slice(0, 8);
      const fileName = `assets/theme-init.${hash}.js`;
      hashedPath = `/${fileName}`;
      this.emitFile({
        type: 'asset',
        fileName,
        source,
      });
    },
    transformIndexHtml(html) {
      if (!hashedPath) return html;
      return html.replace(
        '<script src="/theme-init.js"></script>',
        `<script src="${hashedPath}"></script>`,
      );
    },
  };
}

/**
 * Parses a flat ESM barrel file (`export { a, b as c } from './rel.mjs';`) into
 * a map of `exportedName -> { file, orig }` so Rollup's `manualChunks` DFS does
 * not pull unrelated sibling subtrees across package barrels.
 */
function parseFlatEsmBarrel(
  barrelPath: string,
): Map<string, { file: string; orig: string }> | null {
  if (!existsSync(barrelPath)) return null;
  const barrelDir = dirname(barrelPath);
  const source = readFileSync(barrelPath, 'utf-8');
  const exportMap = new Map<string, { file: string; orig: string }>();
  const lineRe = /^export\s*\{([^}]+)\}\s*from\s*['"](\.[^'"]+)['"];?\s*$/gm;
  let match: RegExpExecArray | null;
  while ((match = lineRe.exec(source)) !== null) {
    const [, specList, relPath] = match;
    const targetFile = resolvePath(barrelDir, relPath);
    if (!existsSync(targetFile)) continue;
    for (const rawSpec of specList.split(',')) {
      const spec = rawSpec.trim();
      if (!spec) continue;
      const asParts = spec.split(/\s+as\s+/);
      const orig = asParts[0].trim();
      const exported = (asParts[1] ?? asParts[0]).trim();
      if (orig && exported) {
        exportMap.set(exported, { file: targetFile, orig });
      }
    }
  }
  return exportMap.size > 0 ? exportMap : null;
}

/**
 * [PERF-02] True async `domMax` code-splitting for Motion v12:
 * `motion/react` uses an `import * as fm from 'framer-motion'` Turbopack shim,
 * and `framer-motion` imports from `motion-dom` / `motion-utils` top-level
 * barrels whose static re-exports link `LazyMotion` and `domMax` inside Rollup's
 * `manualChunks` DFS. In production builds:
 * 1. Resolve `motion-primitives.tsx` to only the 4 eager shell exports
 *    (`LazyMotion`, `MotionConfig`, `AnimatePresence`, `m`) and
 *    `motion-features.ts` directly to `features-max.mjs`.
 * 2. Rewrite named `motion-dom` / `motion-utils` barrel imports inside Motion's
 *    ESM modules to their leaf files parsed dynamically from each barrel.
 * Result: Rollup places `domMax` (drag, layout, projection, gestures) in a true
 * lazy async chunk (~100 kB) with ZERO `<link rel="modulepreload">` on initial load.
 */
function slimMotionSplitPlugin(): Plugin {
  const SLIM_ID = '\0citra-motion-slim';
  const DOM_MAX_ID = '\0citra-motion-dom-max';

  let paths: {
    lazyMotion: string;
    motionConfig: string;
    animatePresence: string;
    mProxy: string;
    domMax: string;
  } | null = null;
  const barrelMaps = new Map<
    string,
    Map<string, { file: string; orig: string }>
  >();

  try {
    const fmDir = dirname(nodeRequire.resolve('framer-motion/package.json'));
    const candidate = {
      lazyMotion: resolvePath(fmDir, 'dist/es/components/LazyMotion/index.mjs'),
      motionConfig: resolvePath(fmDir, 'dist/es/components/MotionConfig/index.mjs'),
      animatePresence: resolvePath(fmDir, 'dist/es/components/AnimatePresence/index.mjs'),
      mProxy: resolvePath(fmDir, 'dist/es/render/components/m/proxy.mjs'),
      domMax: resolvePath(fmDir, 'dist/es/render/dom/features-max.mjs'),
    };
    if (Object.values(candidate).every((filePath) => existsSync(filePath))) {
      paths = candidate;
    }

    for (const pkg of ['motion-dom', 'motion-utils']) {
      const barrel = resolvePath(fmDir, `../${pkg}/dist/es/index.mjs`);
      const parsed = parseFlatEsmBarrel(barrel);
      if (parsed) {
        barrelMaps.set(pkg, parsed);
      }
    }
  } catch {
    paths = null;
  }

  return {
    name: 'citra-slim-motion-split',
    enforce: 'pre',
    apply: 'build',
    resolveId(source, importer) {
      if (source !== 'motion/react' || !paths || !importer) return null;
      const normalizedImporter = importer.replace(/\\/g, '/');
      if (normalizedImporter.endsWith('/src/components/ui/motion-primitives.tsx')) {
        return SLIM_ID;
      }
      if (normalizedImporter.endsWith('/src/components/ui/motion-features.ts')) {
        return DOM_MAX_ID;
      }
      return null;
    },
    load(id) {
      if (!paths) return null;
      if (id === SLIM_ID) {
        return [
          `export { LazyMotion } from ${JSON.stringify(paths.lazyMotion)};`,
          `export { MotionConfig } from ${JSON.stringify(paths.motionConfig)};`,
          `export { AnimatePresence } from ${JSON.stringify(paths.animatePresence)};`,
          `export { m } from ${JSON.stringify(paths.mProxy)};`,
        ].join('\n');
      }
      if (id === DOM_MAX_ID) {
        return `export { domMax } from ${JSON.stringify(paths.domMax)};`;
      }
      return null;
    },
    transform(code, id) {
      if (barrelMaps.size === 0) return null;
      const normalizedId = id.replace(/\\/g, '/');
      if (
        !normalizedId.includes('/framer-motion/dist/es/') &&
        !normalizedId.includes('/motion-dom/dist/es/')
      ) {
        return null;
      }
      const importRe =
        /import\s*\{([^}]+)\}\s*from\s*['"](motion-dom|motion-utils)['"];?/g;
      let changed = false;
      const transformed = code.replace(
        importRe,
        (fullMatch, specList: string, pkgName: string) => {
          const map = barrelMaps.get(pkgName);
          if (!map) return fullMatch;
          const byFile = new Map<string, string[]>();
          const fallbackSpecs: string[] = [];
          for (const rawSpec of specList.split(',')) {
            const spec = rawSpec.trim();
            if (!spec) continue;
            const asParts = spec.split(/\s+as\s+/);
            const imported = asParts[0].trim();
            const local = (asParts[1] ?? asParts[0]).trim();
            const resolved = map.get(imported);
            if (!resolved) {
              fallbackSpecs.push(spec);
              continue;
            }
            const formatted =
              resolved.orig === local
                ? local
                : `${resolved.orig} as ${local}`;
            const bucket = byFile.get(resolved.file) ?? [];
            bucket.push(formatted);
            byFile.set(resolved.file, bucket);
          }
          if (byFile.size === 0) return fullMatch;
          changed = true;
          const lines: string[] = [];
          byFile.forEach((specs, targetFile) => {
            lines.push(
              `import { ${specs.join(', ')} } from ${JSON.stringify(targetFile)};`,
            );
          });
          if (fallbackSpecs.length > 0) {
            lines.push(
              `import { ${fallbackSpecs.join(', ')} } from ${JSON.stringify(pkgName)};`,
            );
          }
          return lines.join('\n');
        },
      );
      return changed ? { code: transformed, map: null } : null;
    },
  };
}

export default defineConfig({
  plugins: [react(), hashedThemeInitPlugin(), slimMotionSplitPlugin()],
  resolve: {
    alias: [
      {
        find: '@',
        replacement: fileURLToPath(new URL('./src', import.meta.url)),
      },
    ],
  },
  build: {
    // Split large dependency trees into separate chunks so they can be cached
    // independently across deploys. Vendor (React) and UI (Radix + Lucide + shared ui/)
    // rarely change, and experimentalMinChunkSize prevents micro-chunk waterfalls ([PERF-10]).
    rollupOptions: {
      output: {
        experimentalMinChunkSize: 10000,
        manualChunks(id) {
          if (
            id.includes('node_modules/react/') ||
            id.includes('node_modules/react-dom/') ||
            id.includes('node_modules/react-router') ||
            id.includes('node_modules/@remix-run/router') ||
            id.includes('node_modules/scheduler/')
          ) {
            return 'vendor';
          }
          if (id.includes('node_modules/@tanstack/')) {
            return 'query';
          }
          if (id.includes('/src/components/ui/motion-features')) {
            // Keep `motion-features` outside manualChunks so Rollup places `domMax`
            // and all exclusive drag/layout/projection modules into a true async chunk ([PERF-02]).
            return undefined;
          }
          if (
            id.includes('node_modules/i18next') ||
            id.includes('node_modules/react-i18next') ||
            id.includes('/src/i18n/')
          ) {
            return 'i18n';
          }
          if (
            id.includes('node_modules/@radix-ui/') ||
            id.includes('node_modules/lucide-react') ||
            id.includes('node_modules/class-variance-authority') ||
            id.includes('node_modules/clsx') ||
            id.includes('node_modules/tailwind-merge') ||
            id.includes('/src/components/ui/')
          ) {
            return 'ui';
          }
          if (id.includes('/src/components/landing/')) {
            return 'landing-widgets';
          }
          if (
            id.includes('/src/pages/LoginPage') ||
            id.includes('/src/pages/RegisterPage') ||
            id.includes('/src/components/AuthSplitShell') ||
            id.includes('/src/components/GoogleAuthButton')
          ) {
            return 'auth';
          }
          return undefined;
        },
      },
    },
  },
  server: {
    port: 5173,
    proxy: {
      '/api': {
        target: process.env.VITE_API_PROXY_TARGET || defaultApiTarget,
        changeOrigin: true,
      },
    },
  },
  preview: {
    port: 4173,
    proxy: {
      '/api': {
        target: process.env.VITE_API_PROXY_TARGET || defaultApiTarget,
        changeOrigin: true,
      },
    },
  },
});
