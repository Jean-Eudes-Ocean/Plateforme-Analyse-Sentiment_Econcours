import { Component, OnInit, inject, ChangeDetectorRef } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { ApiService } from '../../api.service';

@Component({
  selector: 'app-users',
  standalone: true,
  imports: [CommonModule, FormsModule],
  templateUrl: './users.html',
  styleUrls: ['./users.scss']
})
export class UsersComponent implements OnInit {
  private apiService = inject(ApiService);
  private cdr = inject(ChangeDetectorRef);

  users: any[] = [];
  loading = false;
  error = '';

  // Modal d'ajout/édition
  showModal = false;
  modalMode: 'add' | 'edit' | 'password' = 'add';
  selectedUser: any = null;

  // Formulaire (simplifié)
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
        this.users = data;
        this.loading = false;
        this.cdr.markForCheck();
      },
      error: (err) => {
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
    this.formData = { ...user, motDePasse: '' }; // mot de passe vide en édition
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
    if (this.modalMode === 'add') {
      this.apiService.createUser(this.formData).subscribe({
        next: () => {
          this.closeModal();
          this.loadUsers();
        },
        error: (err) => alert(err.error?.error || 'Erreur lors de la création')
      });
    } else if (this.modalMode === 'edit') {
      this.apiService.updateUser(this.selectedUser.id, this.formData).subscribe({
        next: () => {
          this.closeModal();
          this.loadUsers();
        },
        error: (err) => alert('Erreur lors de la modification')
      });
    } else if (this.modalMode === 'password') {
      this.apiService.changePassword(this.selectedUser.id, this.formData.motDePasse).subscribe({
        next: () => {
          this.closeModal();
          alert('Mot de passe mis à jour avec succès');
        },
        error: (err) => alert(err.error?.error || 'Erreur lors du changement de mot de passe')
      });
    }
  }

  deleteUser(id: number) {
    if (confirm('Voulez-vous vraiment supprimer cet utilisateur ?')) {
      this.apiService.deleteUser(id).subscribe({
        next: () => this.loadUsers(),
        error: () => alert('Erreur lors de la suppression')
      });
    }
  }

  toggleActif(user: any) {
    const updated = { actif: !user.actif };
    this.apiService.updateUser(user.id, updated).subscribe({
      next: () => this.loadUsers(),
      error: () => alert('Erreur lors du changement de statut')
    });
  }
}
