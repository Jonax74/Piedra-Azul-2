import { routes } from './app.routes';

describe('application routes', () => {
  it('restricts availability management to administrators', () => {
    const layoutRoute = routes.find((route) => route.path === '');
    const availabilityRoute = layoutRoute?.children?.find(
      (route) => route.path === 'disponibilidad',
    );

    expect(availabilityRoute?.data?.['roles']).toEqual(['ADMIN']);
  });

  it('allows doctors and schedulers to access the appointments report', () => {
    const layoutRoute = routes.find((route) => route.path === '');
    const reportRoute = layoutRoute?.children?.find(
      (route) => route.path === 'reporte-citas',
    );

    expect(reportRoute?.data?.['roles']).toEqual(['MEDICO', 'AGENDADOR']);
    expect(reportRoute?.loadComponent).toBeDefined();
  });
});
