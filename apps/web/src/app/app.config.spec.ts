import { TestBed } from '@angular/core/testing';
import { LocalStorageService } from '@rn-forge/ng/core';
import { NGX_ECHARTS_CONFIG } from 'ngx-echarts';
import { appConfig } from './app.config';

describe('appConfig', () => {
  beforeEach(() => {
    localStorage.clear();
    TestBed.configureTestingModule({ providers: appConfig.providers });
  });

  it('configures ngkit so LocalStorageService round-trips JSON', () => {
    const storage = TestBed.inject(LocalStorageService);
    storage.setJSON('prefs', { theme: 'dark' });
    expect(storage.getJSON<{ theme: string }>('prefs')).toEqual({
      theme: 'dark',
    });
  });

  it('loads ECharts on demand', async () => {
    const { echarts } = TestBed.inject(NGX_ECHARTS_CONFIG);
    expect(await echarts()).toHaveProperty('init');
  });
});
