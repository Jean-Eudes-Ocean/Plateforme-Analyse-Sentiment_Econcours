import { inject } from '@angular/core';
import { CanActivateFn, Router } from '@angular/router';
import { AuthService } from './auth.service';

export const authGuard: CanActivateFn = (route, state) => {
  const authService = inject(AuthService);
  const router = inject(Router);

  if (!authService.isLoggedIn()) {
    return router.parseUrl('/login');
  }

  // Vérification de rôle par route
  const expectedRole = route.data?.['role'];
  
  if (expectedRole === 'ADMIN' && !authService.isAdmin()) {
    // Un décideur essaie d'aller sur une page admin
    return router.parseUrl('/dashboard');
  }
  
  if (expectedRole === 'DECIDEUR' && authService.isAdmin()) {
    // Un admin essaie d'aller sur une page décideur.
    // On l'autorise pour qu'il puisse voir toutes les publications !
    return true;
  }

  return true;
};
