import { Injectable, inject } from '@angular/core';
import { Router } from '@angular/router';

@Injectable({
  providedIn: 'root'
})
export class AuthService {
  private router = inject(Router);

  getToken(): string | null {
    return localStorage.getItem('auth_token');
  }

  getRole(): string | null {
    return localStorage.getItem('user_role');
  }

  isLoggedIn(): boolean {
    return !!this.getToken();
  }

  isAdmin(): boolean {
    return this.getRole() === 'ADMIN';
  }

  isDecideur(): boolean {
    return this.getRole() === 'DECIDEUR';
  }

  setSession(token: string, role: string, name?: string) {
    localStorage.setItem('auth_token', token);
    localStorage.setItem('user_role', role);
    if (name) localStorage.setItem('user_name', name);
  }

  getUserName(): string {
    return localStorage.getItem('user_name') || 'Décideur';
  }

  logout() {
    localStorage.removeItem('auth_token');
    localStorage.removeItem('user_role');
    this.router.navigate(['/login']);
  }
}
