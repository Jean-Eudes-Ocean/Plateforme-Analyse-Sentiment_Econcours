import { Injectable } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable } from 'rxjs';

@Injectable({
  providedIn: 'root'
})
export class ApiService {
  private baseUrl = 'http://localhost:8080/api';

  constructor(private http: HttpClient) { }

  getStats(): Observable<any> {
    return this.http.get(`${this.baseUrl}/stats`);
  }

  getStatsByService(): Observable<any> {
    return this.http.get(`${this.baseUrl}/stats/by-service`);
  }

  getWordCloudData(service: string = 'ALL', polarite: string = 'NEGATIF'): Observable<any[]> {
    return this.http.get<any[]>(`${this.baseUrl}/stats/wordcloud?service=${service}&polarite=${polarite}`);
  }

  // --- Authentification ---
  login(email: string, password: string): Observable<any> {
    return this.http.post(`http://localhost:8080/api/auth/login`, { email, password });
  }

  getRecentPublications(page: number = 0, size: number = 20, service: string = 'ALL', sentiment: string = 'ALL', period: string = 'ALL'): Observable<any> {
    return this.http.get<any>(`${this.baseUrl}/publications/recent?page=${page}&size=${size}&service=${service}&sentiment=${sentiment}&period=${period}`);
  }

  // Analyse manuelle d'un commentaire via l'IA
  analyzeText(text: string): Observable<any> {
    return this.http.post(`${this.baseUrl}/analyze`, { text });
  }

  // Exporter les donnees en CSV avec filtres
  exportCSV(service: string, period: string, sentiment: string = 'ALL', dateDebut?: string, dateFin?: string): Observable<Blob> {
    let url = `${this.baseUrl}/dashboard/export?service=${service}&period=${period}&sentiment=${sentiment}`;
    if (dateDebut) url += `&dateDebut=${dateDebut}`;
    if (dateFin)   url += `&dateFin=${dateFin}`;
    return this.http.get(url, { responseType: 'blob' });
  }

  // Exporter la derniere collecte dans le format Corpus_note_final.csv pour annotation manuelle
  exportForAnnotation(): Observable<Blob> {
    return this.http.get(`${this.baseUrl}/dashboard/export/annotation`, { responseType: 'blob' });
  }

  // Annuler le scraping en cours
  cancelScraping(): Observable<any> {
    return this.http.delete(`${this.baseUrl}/scrape/cancel`);
  }

  // Lance le scraping Python en arrière-plan via Spring Boot
  triggerScraping(params: any): Observable<any> {
    return this.http.post(`${this.baseUrl}/scrape/trigger`, params);
  }

  // Interroge l'état du scraping en cours
  getScrapeStatus(): Observable<any> {
    return this.http.get(`${this.baseUrl}/scrape/status`);
  }

  getScrapeLogs(): Observable<any> {
    return this.http.get(`${this.baseUrl}/scrape/logs`);
  }

  // Réinitialiser la base de données
  resetData(): Observable<any> {
    return this.http.delete(`${this.baseUrl}/scrape/reset`);
  }

  // Importe le dernier CSV scraped en base de données et lance l'IA
  triggerScrapeImport(csvPath?: string): Observable<any> {
    return this.http.post(`${this.baseUrl}/scrape/import`, csvPath ? { csvPath } : {});
  }

  // Importer directement le corpus annoté (corpus_note.csv)
  importCorpus(): Observable<any> {
    return this.http.post(`${this.baseUrl}/scrape/import-corpus`, {});
  }

  // --- Gestion des Utilisateurs (Admin) ---
  getUsers(): Observable<any[]> {
    return this.http.get<any[]>(`${this.baseUrl}/admin/utilisateurs`);
  }

  createUser(user: any): Observable<any> {
    return this.http.post(`${this.baseUrl}/admin/utilisateurs`, user);
  }

  updateUser(id: number, user: any): Observable<any> {
    return this.http.put(`${this.baseUrl}/admin/utilisateurs/${id}`, user);
  }

  deleteUser(id: number): Observable<any> {
    return this.http.delete(`${this.baseUrl}/admin/utilisateurs/${id}`);
  }

  changePassword(id: number, motDePasse: string): Observable<any> {
    return this.http.put(`${this.baseUrl}/admin/utilisateurs/${id}/password`, { motDePasse });
  }

  // --- Configuration (Admin) ---
  getConfigurations(): Observable<any[]> {
    return this.http.get<any[]>(`${this.baseUrl}/admin/config`);
  }

  updateConfiguration(id: number, config: any): Observable<any> {
    return this.http.put(`${this.baseUrl}/admin/config/${id}`, config);
  }
}
