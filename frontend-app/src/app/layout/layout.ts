import { Component } from '@angular/core';
import { inject } from '@angular/core';
import { RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { Auth } from '../core/services/auth';

@Component({
  imports: [RouterLink, RouterLinkActive, RouterOutlet],
  selector: 'app-layout',
  styleUrl: './layout.scss',
  templateUrl: './layout.html',
})
export class Layout {
  readonly auth = inject(Auth);

  readonly navigation = [
    { label: 'Resumen', path: '/dashboard', roles: [] },
    { label: 'Agendar cita', path: '/agendar-cita', roles: ['PACIENTE', 'AGENDADOR'] },
    { label: 'Registrar Paciente', path: '/registrar-paciente', roles: ['AGENDADOR'] },
    { label: 'Mis citas', path: '/mis-citas', roles: ['PACIENTE'] },
    { label: 'Historial de Citas', path: '/historial', roles: ['PACIENTE'] },
    { label: 'Agenda', path: '/agenda', roles: ['ADMIN', 'AGENDADOR', 'MEDICO', 'AUDITOR'] },
    { label: 'Historial', path: '/historial-citas', roles: ['ADMIN', 'AGENDADOR', 'MEDICO', 'AUDITOR'] },
    { label: 'Reporte de citas', path: '/reporte-citas', roles: ['MEDICO', 'AGENDADOR', 'AUDITOR'] },
    { label: 'Médicos', path: '/medicos', roles: ['ADMIN'] },
    { label: 'Disponibilidad', path: '/disponibilidad', roles: ['ADMIN'] },
    { label: 'Configuración', path: '/configuracion', roles: ['ADMIN'] },
  ];

  isVisible(roles: string[]): boolean {
    return this.auth.hasAnyRole(roles);
  }

  logout(): void {
    void this.auth.logout();
  }
}
