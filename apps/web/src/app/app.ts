import { HttpStatusCode } from '@angular/common/http';
import { Component, OnInit, signal } from '@angular/core';
import { RouterOutlet } from '@angular/router';
import { problemMessage } from '@rn-forge/ng/core';
import { RnfToastStack } from '@rn-forge/ng-tailwind';
import { livezList } from './api/client';
import { ApiState } from './shell/api-state';
import { Shell } from './shell/shell';

const failure = (status: number) =>
  // HttpClient reports a request that got no response as status 0.
  status < HttpStatusCode.Continue
    ? 'The API cannot be reached.'
    : `The API answered with status ${status}.`;

@Component({
  imports: [RnfToastStack, RouterOutlet, Shell],
  selector: 'app-root',
  templateUrl: './app.html',
})
export class App implements OnInit {
  protected readonly apiState = signal<ApiState>({ status: 'checking' });

  ngOnInit(): void {
    void this.checkApi();
  }

  private async checkApi(): Promise<void> {
    try {
      await livezList({ throwOnError: true });
      this.apiState.set({ status: 'up' });
    } catch (error) {
      this.apiState.set({
        status: 'down',
        message: problemMessage(error, failure),
      });
    }
  }
}
