import { Routes } from '@angular/router';
import { LoginComponent } from './components/login/login';
import { DashboardComponent } from './components/dashboard/dashboard';
import { AdminDashboardComponent } from './components/admin-dashboard/admin-dashboard';
import { CollecteComponent } from './components/collecte/collecte';
import { UsersComponent } from './components/users/users';
import { ConfigComponent } from './components/config/config';
import { LandingComponent } from './components/landing/landing';
import { authGuard } from './auth.guard';

export const routes: Routes = [
  { path: '', redirectTo: '/home', pathMatch: 'full' },
  { path: 'home', component: LandingComponent },
  { path: 'login', component: LoginComponent },
  { 
    path: 'dashboard', 
    component: DashboardComponent,
    canActivate: [authGuard],
    data: { role: 'DECIDEUR' }
  },
  { 
    path: 'admin', 
    component: AdminDashboardComponent,
    canActivate: [authGuard],
    data: { role: 'ADMIN' }
  },
  { 
    path: 'admin/collecte', 
    component: CollecteComponent,
    canActivate: [authGuard],
    data: { role: 'ADMIN' }
  },
  { 
    path: 'admin/utilisateurs', 
    component: UsersComponent,
    canActivate: [authGuard],
    data: { role: 'ADMIN' }
  },
  { 
    path: 'admin/config', 
    component: ConfigComponent,
    canActivate: [authGuard],
    data: { role: 'ADMIN' }
  },
  { path: '**', redirectTo: '/home' }
];
