import { Component, inject, ChangeDetectorRef } from '@angular/core';
import { Router } from '@angular/router';
import { ApiService } from '../../api.service';
import { AuthService } from '../../auth.service';
import { FormsModule } from '@angular/forms';
import { CommonModule } from '@angular/common';

@Component({
  selector: 'app-login',
  standalone: true,
  imports: [CommonModule, FormsModule],
  templateUrl: './login.html',
  styleUrls: ['./login.scss']
})
export class LoginComponent {
  private router = inject(Router);
  private apiService = inject(ApiService);
  private authService = inject(AuthService);
  private cdr = inject(ChangeDetectorRef);

  email = '';
  password = '';
  errorMessage = '';
  isLoading = false;

  fillCredentials(email: string, pass: string) {
    this.email = email;
    this.password = pass;
    this.errorMessage = '';
    this.cdr.markForCheck();
  }

  onLogin() {
    this.errorMessage = '';
    this.isLoading = true;
    this.cdr.markForCheck();

    this.apiService.login(this.email, this.password).subscribe({
      next: (res) => {
        // Sauvegarder le token JWT et le rôle
        this.authService.setSession(res.token, res.role, res.nom ? `${res.prenom || ''} ${res.nom}`.trim() : undefined);
        
        this.isLoading = false;
        this.cdr.markForCheck();
        
        // Redirection conditionnelle
        if (this.authService.isAdmin()) {
          this.router.navigate(['/admin']);
        } else {
          this.router.navigate(['/dashboard']);
        }
      },
      error: (err) => {
        this.isLoading = false;
        this.errorMessage = 'Identifiants incorrects ou serveur indisponible.';
        this.cdr.markForCheck();
      }
    });
  }
}
