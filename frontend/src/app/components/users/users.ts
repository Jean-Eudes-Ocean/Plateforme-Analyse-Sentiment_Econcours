import { Component, OnInit, inject, ChangeDetectorRef, HostListener } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { RouterModule } from '@angular/router';
import { ApiService } from '../../api.service';
import { AuthService } from '../../auth.service';
import { ThemeService } from '../../theme.service';

@Component({
  selector: 'app-users',
  standalone: true,
  imports: [CommonModule, FormsModule, RouterModule],
  templateUrl: './users.html',
  styleUrls: ['./users.scss']
})
export class UsersComponent implements OnInit {
  private apiService = inject(ApiService);
  private authService = inject(AuthService);
  public themeService = inject(ThemeService);
  private cdr = inject(ChangeDetectorRef);

  get isDarkMode(): boolean {
    return this.themeService.isDark();
  }

  toggleTheme() {
    this.themeService.toggleTheme();
  }

  showUserMenu: boolean = false;

  toggleUserMenu() {
    this.showUserMenu = !this.showUserMenu;
  }

  @HostListener('document:click', ['$event'])
  onDocumentClick(event: MouseEvent) {
    const target = event.target as HTMLElement;
    if (!target.closest('.user-profile')) {
      this.showUserMenu = false;
    }
  }

  logout() {
    this.authService.logout();
  }

  get adminName(): string {
    return this.authService.getUserName() || 'Administrateur';
  }

  users: any[] = [];
  loading = false;
  error = '';
  successMsg = '';

  // Modal d'ajout/édition
  showModal = false;
  modalMode: 'add' | 'edit' | 'password' = 'add';
  selectedUser: any = null;

  formData = {
    nom: '',
    prenom: '',
    email: '',
    role: 'DECIDEUR',
    motDePasse: '',
    actif: true
  };

  ngOnInit() {
    this.loadUsers();
  }

  loadUsers() {
    this.loading = true;
    this.error = '';
    this.cdr.markForCheck();

    this.apiService.getUsers().subscribe({
      next: (data) => {
        this.users = data || [];
        this.loading = false;
        this.cdr.markForCheck();
      },
      error: () => {
        this.error = 'Erreur lors du chargement des utilisateurs.';
        this.loading = false;
        this.cdr.markForCheck();
      }
    });
  }

  openAddModal() {
    this.modalMode = 'add';
    this.formData = { nom: '', prenom: '', email: '', role: 'DECIDEUR', motDePasse: '', actif: true };
    this.showModal = true;
  }

  openEditModal(user: any) {
    this.modalMode = 'edit';
    this.selectedUser = user;
    this.formData = {
      nom: user.nom || '',
      prenom: user.prenom || '',
      email: user.email || '',
      role: user.role || 'DECIDEUR',
      motDePasse: '',
      actif: user.actif ?? true
    };
    this.showModal = true;
  }

  openPasswordModal(user: any) {
    this.modalMode = 'password';
    this.selectedUser = user;
    this.formData.motDePasse = '';
    this.showModal = true;
  }

  closeModal() {
    this.showModal = false;
    this.selectedUser = null;
  }

  submitForm() {
    this.error = '';
    this.successMsg = '';

    if (this.modalMode === 'add') {
      if (!this.formData.email || !this.formData.motDePasse) {
        this.error = 'Veuillez renseigner un email et un mot de passe valide.';
        return;
      }
      this.apiService.createUser(this.formData).subscribe({
        next: () => {
          this.closeModal();
          this.successMsg = 'Utilisateur créé avec succès !';
          this.loadUsers();
          setTimeout(() => { this.successMsg = ''; this.cdr.markForCheck(); }, 4000);
        },
        error: (err) => {
          this.error = err.error?.error || 'Erreur lors de la création de l\'utilisateur.';
          this.cdr.markForCheck();
        }
      });
    } else if (this.modalMode === 'edit') {
      const updatePayload = {
        nom: this.formData.nom,
        prenom: this.formData.prenom,
        role: this.formData.role,
        actif: this.formData.actif
      };
      this.apiService.updateUser(this.selectedUser.id, updatePayload).subscribe({
        next: () => {
          this.closeModal();
          this.successMsg = 'Utilisateur mis à jour avec succès.';
          this.loadUsers();
          setTimeout(() => { this.successMsg = ''; this.cdr.markForCheck(); }, 4000);
        },
        error: () => {
          this.error = 'Erreur lors de la modification de l\'utilisateur.';
          this.cdr.markForCheck();
        }
      });
    } else if (this.modalMode === 'password') {
      if (!this.formData.motDePasse || this.formData.motDePasse.length < 6) {
        this.error = 'Le mot de passe doit comporter au moins 6 caractères.';
        return;
      }
      this.apiService.changePassword(this.selectedUser.id, this.formData.motDePasse).subscribe({
        next: () => {
          this.closeModal();
          this.successMsg = 'Mot de passe modifié avec succès.';
          setTimeout(() => { this.successMsg = ''; this.cdr.markForCheck(); }, 4000);
        },
        error: (err) => {
          this.error = err.error?.error || 'Erreur lors du changement de mot de passe.';
          this.cdr.markForCheck();
        }
      });
    }
  }

  deleteUser(user: any) {
    if (user.email === 'admin@minfonpub.bf') {
      alert('Impossible de supprimer le compte administrateur principal.');
      return;
    }
    if (confirm(`Confirmez-vous la suppression du compte de ${user.prenom} ${user.nom} (${user.email}) ?`)) {
      this.apiService.deleteUser(user.id).subscribe({
        next: () => {
          this.successMsg = 'Utilisateur supprimé avec succès.';
          this.loadUsers();
          setTimeout(() => { this.successMsg = ''; this.cdr.markForCheck(); }, 4000);
        },
        error: () => {
          this.error = 'Erreur lors de la suppression de l\'utilisateur.';
          this.cdr.markForCheck();
        }
      });
    }
  }

  toggleActif(user: any) {
    if (user.email === 'admin@minfonpub.bf') {
      alert('Impossible de désactiver le compte administrateur principal.');
      return;
    }
    const updated = { actif: !user.actif };
    this.apiService.updateUser(user.id, updated).subscribe({
      next: () => {
        user.actif = !user.actif;
        this.cdr.markForCheck();
      },
      error: () => {
        this.error = 'Erreur lors du changement de statut.';
        this.cdr.markForCheck();
      }
    });
  }
}
