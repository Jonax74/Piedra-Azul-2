import { Routes } from '@angular/router';
import { authGuard } from './core/guards/auth-guard';
import { roleGuard } from './core/guards/role-guard';
import { Layout } from './layout/layout';
import { Login } from './pages/login/login';
import { Dashboard } from './pages/dashboard/dashboard';
import { RegistroPaciente } from './pages/registro-paciente/registro-paciente';

const loadAgenda = () => import('./pages/agenda/agenda').then((m) => m.Agenda);

export const routes: Routes = [
	{ path: 'login', component: Login },
	{ path: 'registro', component: RegistroPaciente },
	{ path: 'registro-paciente', redirectTo: 'registro', pathMatch: 'full' },
	{
		path: '',
		component: Layout,
		canActivate: [authGuard],
		children: [
			{ path: 'dashboard', component: Dashboard },
			{ path: 'registrar-paciente', component: RegistroPaciente, canActivate: [roleGuard], data: { roles: ['AGENDADOR'], staffRegistration: true } },
			{ path: 'agenda', loadComponent: loadAgenda, canActivate: [roleGuard], data: { roles: ['ADMIN', 'AGENDADOR', 'MEDICO', 'AUDITOR'], seccion: 'agenda' } },
			{ path: 'historial-citas', loadComponent: loadAgenda, canActivate: [roleGuard], data: { roles: ['ADMIN', 'AGENDADOR', 'MEDICO', 'AUDITOR'], seccion: 'historial' } },
			{ path: 'reporte-citas', loadComponent: () => import('./pages/reporte-citas/reporte-citas').then((m) => m.ReporteCitas), canActivate: [roleGuard], data: { roles: ['MEDICO', 'AGENDADOR', 'AUDITOR'] } },
			{ path: 'agendar-cita', loadComponent: () => import('./pages/agendar-cita/agendar-cita').then((m) => m.AgendarCita), canActivate: [roleGuard], data: { roles: ['PACIENTE', 'AGENDADOR'] } },
			{ path: 'mis-citas', loadComponent: () => import('./pages/mis-citas/mis-citas').then((m) => m.MisCitas), canActivate: [roleGuard], data: { roles: ['PACIENTE'] } },
			{ path: 'historial', loadComponent: () => import('./pages/historial/historial').then((m) => m.Historial), canActivate: [roleGuard], data: { roles: ['PACIENTE'] } },
			{ path: 'medicos', loadComponent: () => import('./pages/medicos/medicos').then((m) => m.Medicos), canActivate: [roleGuard], data: { roles: ['ADMIN'] } },
			{ path: 'disponibilidad', loadComponent: () => import('./pages/disponibilidad/disponibilidad').then((m) => m.Disponibilidad), canActivate: [roleGuard], data: { roles: ['ADMIN'] } },
			{ path: 'configuracion', loadComponent: () => import('./pages/configuracion/configuracion').then((m) => m.Configuracion), canActivate: [roleGuard], data: { roles: ['ADMIN'] } },
			{ path: '', pathMatch: 'full', redirectTo: 'dashboard' },
		],
	},
	{ path: '**', redirectTo: '' },
];
