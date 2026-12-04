import { Injectable } from '@angular/core';
import { BehaviorSubject } from 'rxjs';

export type ThemeMode = 'light' | 'dark';

@Injectable({
  providedIn: 'root'
})
export class ThemeService {
  private readonly THEME_KEY = 'sentiment-platform-theme';
  private isDarkSubject = new BehaviorSubject<boolean>(false);
  public isDarkMode$ = this.isDarkSubject.asObservable();

  constructor() {
    this.initTheme();
  }

  private initTheme() {
    const saved = localStorage.getItem(this.THEME_KEY);
    if (saved === 'dark' || saved === 'light') {
      this.setTheme(saved === 'dark');
    } else {
      // Préférence système
      const prefersDark = window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches;
      this.setTheme(prefersDark);
    }
  }

  public toggleTheme(): boolean {
    const nextState = !this.isDarkSubject.value;
    this.setTheme(nextState);
    return nextState;
  }

  public setTheme(isDark: boolean) {
    this.isDarkSubject.next(isDark);
    localStorage.setItem(this.THEME_KEY, isDark ? 'dark' : 'light');
    if (isDark) {
      document.documentElement.setAttribute('data-theme', 'dark');
      document.body.classList.add('dark-theme');
    } else {
      document.documentElement.removeAttribute('data-theme');
      document.body.classList.remove('dark-theme');
    }
  }

  public isDark(): boolean {
    return this.isDarkSubject.value;
  }
}
