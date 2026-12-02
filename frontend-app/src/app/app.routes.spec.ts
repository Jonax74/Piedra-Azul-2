import { routes } from './app.routes';

describe('application routes', () => {
  it('restricts availability management to administrators', () => {
    const layoutRoute = routes.find((route) => route.path === '');
    const availabilityRoute = layoutRoute?.children?.find(
      (route) => route.path === 'disponibilidad',
    );

    expect(availabilityRoute?.data?.['roles']).toEqual(['ADMIN']);
  });

  it('allows doctors, schedulers, and auditors to access the appointments report', () => {
    const layoutRoute = routes.find((route) => route.path === '');
    const reportRoute = layoutRoute?.children?.find(
      (route) => route.path === 'reporte-citas',
    );

    expect(reportRoute?.data?.['roles']).toEqual(['MEDICO', 'AGENDADOR', 'AUDITOR']);
    expect(reportRoute?.loadComponent).toBeDefined();
  });

  it('uses the Agenda component for staff history without changing patient history', () => {
    const layoutRoute = routes.find((route) => route.path === '');
    const agendaRoute = layoutRoute?.children?.find(
      (route) => route.path === 'agenda',
    );
    const staffHistoryRoute = layoutRoute?.children?.find(
      (route) => route.path === 'historial-citas',
    );
    const patientHistoryRoute = layoutRoute?.children?.find(
      (route) => route.path === 'historial',
    );

    expect(agendaRoute?.data?.['seccion']).toBe('agenda');
    expect(agendaRoute?.data?.['roles']).toEqual(['ADMIN', 'AGENDADOR', 'MEDICO', 'AUDITOR']);
    expect(staffHistoryRoute?.data?.['roles']).toEqual(['ADMIN', 'AGENDADOR', 'MEDICO', 'AUDITOR']);
    expect(staffHistoryRoute?.data?.['seccion']).toBe('historial');
    expect(staffHistoryRoute?.loadComponent).toBe(agendaRoute?.loadComponent);
    expect(patientHistoryRoute?.data?.['roles']).toEqual(['PACIENTE']);
  });
});
