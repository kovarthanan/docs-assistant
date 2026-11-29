import { Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ApiService, Source } from './core/api.service';

interface Message {
  role: 'user' | 'assistant';
  text: string;
  sources?: Source[];
  suggestions?: string[];
}

@Component({
  selector: 'app-root',
  imports: [FormsModule],
  templateUrl: './app.html',
  styleUrl: './app.scss',
})
export class App {
  private readonly api = inject(ApiService);

  readonly docs = signal<{ name: string; chunks: number }[]>([]);
  readonly messages = signal<Message[]>([]);
  readonly uploading = signal(false);
  readonly asking = signal(false);
  readonly error = signal<string | null>(null);
  question = '';

  onFile(event: Event): void {
    const input = event.target as HTMLInputElement;
    const file = input.files?.[0];
    if (!file) return;
    this.uploading.set(true);
    this.error.set(null);
    this.api.upload(file).subscribe({
      next: (r) => {
        this.docs.update((d) => [...d, { name: r.file, chunks: r.chunks }]);
        this.messages.update((m) => [...m, {
          role: 'assistant',
          text: `✅ "${r.file}" is ready (${r.chunks} chunks). Try asking:`,
          suggestions: r.suggestions,
        }]);
        this.uploading.set(false);
        input.value = '';
      },
      error: (e) => {
        this.error.set(this.errorText(e, 'Upload failed'));
        this.uploading.set(false);
        input.value = '';
      },
    });
  }

  ask(preset?: string): void {
    const q = (preset ?? this.question).trim();
    if (q.length < 3 || this.asking()) return;
    this.messages.update((m) => [...m, { role: 'user', text: q }]);
    this.question = '';
    this.asking.set(true);
    this.error.set(null);
    this.api.ask(q).subscribe({
      next: (r) => {
        this.messages.update((m) => [
          ...m,
          { role: 'assistant', text: r.answer, sources: this.cited(r.answer, r.sources) },
        ]);
        this.asking.set(false);
      },
      error: (e) => {
        this.error.set(this.errorText(e, 'Something went wrong'));
        this.asking.set(false);
      },
    });
  }

  /** Show only the sources the answer actually cites, e.g. [1], [3]. */
  private cited(answer: string, sources: Source[]): Source[] {
    const ids = new Set([...answer.matchAll(/\[(\d+)\]/g)].map((m) => Number(m[1])));
    return sources.filter((s) => ids.has(s.id));
  }

  private errorText(e: any, fallback: string): string {
    const detail = e?.error?.detail;
    return typeof detail === 'string' ? detail : fallback;
  }
}