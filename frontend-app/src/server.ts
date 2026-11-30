import {
  AngularNodeAppEngine,
  createNodeRequestHandler,
  isMainModule,
  writeResponseToNodeResponse,
} from '@angular/ssr/node';
import express from 'express';
import { join } from 'node:path';

const browserDistFolder = join(import.meta.dirname, '../browser');

const app = express();
const angularApp = new AngularNodeAppEngine();
//* Cambiar CSP implica también actualizar en angular.json en "serve" > "options" > "headers"
// Orígenes permitidos para conectarse (API y Keycloak). Vienen del entorno para no
// dejar dominios escritos en el código. Valores por defecto: desarrollo local.
const connectOrigins =
  process.env['CSP_CONNECT_ORIGINS'] ?? 'http://localhost:8000 http://localhost:8080';
const frameOrigins = process.env['CSP_FRAME_ORIGINS'] ?? 'http://localhost:8080';

const contentSecurityPolicy = [
  "default-src 'self'",
  "base-uri 'self'",
  "object-src 'none'",
  "frame-ancestors 'self'",
  "form-action 'self'",
  "script-src 'self' 'unsafe-inline'",
  "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
  "font-src 'self' https://fonts.gstatic.com data:",
  "img-src 'self' data: blob:",
  `connect-src 'self' ${connectOrigins}`,
  `frame-src 'self' ${frameOrigins}`,
].join('; ');

app.use((_req, res, next) => {
  res.setHeader('Content-Security-Policy', contentSecurityPolicy);

  if (process.env['HTTPS_BEHIND_PROXY']?.toLowerCase() === 'true') {
    res.setHeader('Strict-Transport-Security', 'max-age=31536000');
  }

  next();
});

/**
 * Endpoint de salud para el orquestador/healthcheck. Sin dependencias externas.
 */
app.get('/healthz', (_req, res) => {
  res.status(200).json({ status: 'ok' });
});

/**
 * Example Express Rest API endpoints can be defined here.
 * Uncomment and define endpoints as necessary.
 *
 * Example:
 * ```ts
 * app.get('/api/{*splat}', (req, res) => {
 *   // Handle API request
 * });
 * ```
 */

/**
 * Serve static files from /browser
 */
app.use(
  express.static(browserDistFolder, {
    maxAge: '1y',
    index: false,
    redirect: false,
  }),
);

/**
 * Handle all other requests by rendering the Angular application.
 */
app.use((req, res, next) => {
  angularApp
    .handle(req)
    .then((response) =>
      response ? writeResponseToNodeResponse(response, res) : next(),
    )
    .catch(next);
});

/**
 * Start the server if this module is the main entry point, or it is ran via PM2.
 * The server listens on the port defined by the `PORT` environment variable, or defaults to 4000.
 */
if (isMainModule(import.meta.url) || process.env['pm_id']) {
  const port = process.env['PORT'] || 4000;
  app.listen(port, (error) => {
    if (error) {
      throw error;
    }

    console.log(`Node Express server listening on http://localhost:${port}`);
  });
}

/**
 * Request handler used by the Angular CLI (for dev-server and during build) or Firebase Cloud Functions.
 */
export const reqHandler = createNodeRequestHandler(app);
