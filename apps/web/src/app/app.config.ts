import { provideHttpClient, withFetch } from '@angular/common/http';
import {
  ApplicationConfig,
  provideBrowserGlobalErrorListeners,
} from '@angular/core';
import { provideRouter, withComponentInputBinding } from '@angular/router';
import {
  provideRnForgeColorMode,
  provideRnForgeCoreConfig,
} from '@rn-forge/ng/core';
import { provideRnfToasts } from '@rn-forge/ng-tailwind';
import { provideEchartsCore } from 'ngx-echarts';
import { appRoutes } from './app.routes';
import { provideApiClient } from './core/api-client';

export const appConfig: ApplicationConfig = {
  providers: [
    provideBrowserGlobalErrorListeners(),
    provideRouter(appRoutes, withComponentInputBinding()),
    provideHttpClient(withFetch()),
    ...provideApiClient(),
    provideRnForgeCoreConfig({ appName: 'spendlens' }),
    provideRnForgeColorMode({ storageKey: 'spendlens.theme' }),
    provideRnfToasts({ closeLabel: 'Dismiss' }),
    provideEchartsCore({ echarts: () => import('./shared/ui/echarts') }),
  ],
};
