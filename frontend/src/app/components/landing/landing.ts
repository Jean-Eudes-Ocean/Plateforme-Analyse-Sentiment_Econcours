import { Component, inject, ChangeDetectorRef } from '@angular/core';
import { Router } from '@angular/router';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { ApiService } from '../../api.service';
import { AuthService } from '../../auth.service';

@Component({
  selector: 'app-landing',
  standalone: true,
  imports: [CommonModule, FormsModule],
  templateUrl: './landing.html',
  styleUrls: ['./landing.scss']
})
export class LandingComponent {

  private router      = inject(Router);
  private apiService  = inject(ApiService);
  private authService = inject(AuthService);
  private cdr         = inject(ChangeDetectorRef);

  email        = '';
  password     = '';
  isLoading    = false;
  errorMessage = '';

  stats = [
    { value: '1',    label: 'Plateforme e-Concours'     },
    { value: '4',    label: 'Types de Sentiments'        },
    { value: '87%',  label: 'Précision IA (CamemBERT)'  },
    { value: '24/7', label: 'Disponibilité'              }
  ];

  fillCredentials(email: string, pass: string) {
    this.email    = email;
    this.password = pass;
    this.errorMessage = '';
    this.cdr.markForCheck();
  }

  onLogin() {
    this.errorMessage = '';
    this.isLoading    = true;
    this.cdr.markForCheck();

    this.apiService.login(this.email, this.password).subscribe({
      next: (res: any) => {
        this.authService.setSession(
          res.token,
          res.role,
          res.nom ? `${res.prenom || ''} ${res.nom}`.trim() : undefined
        );
        this.isLoading = false;
        this.cdr.markForCheck();

        if (this.authService.isAdmin()) {
          this.router.navigate(['/admin']);
        } else {
          this.router.navigate(['/dashboard']);
        }
      },
      error: () => {
        this.isLoading    = false;
        this.errorMessage = 'Identifiants incorrects ou serveur indisponible.';
        this.cdr.markForCheck();
      }
    });
  }
}
