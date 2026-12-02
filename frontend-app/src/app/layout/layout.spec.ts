import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { Layout } from './layout';
import { Auth } from '../core/services/auth';

describe('Layout', () => {
  let component: Layout;
  let fixture: ComponentFixture<Layout>;
  let roles: string[];
  let auth: {
    username: () => string;
    roles: () => string[];
    hasAnyRole: (roles: string[]) => boolean;
    logout: ReturnType<typeof vi.fn>;
  };

  beforeEach(async () => {
    roles = ['ADMIN'];
    auth = {
      username: () => 'Ana',
      roles: () => roles,
      hasAnyRole: (allowedRoles) => allowedRoles.length === 0 || allowedRoles.some((role) => roles.includes(role)),
      logout: vi.fn(),
    };
    await TestBed.configureTestingModule({
      imports: [Layout],
      providers: [provideRouter([]), { provide: Auth, useValue: auth }],
    }).compileComponents();

    fixture = TestBed.createComponent(Layout);
    component = fixture.componentInstance;
    fixture.detectChanges();
    await fixture.whenStable();
  });

  it('shows admin navigation and delegates logout', () => {
    const element = fixture.nativeElement as HTMLElement;

    expect(component.isVisible(['ADMIN'])).toBe(true);
    expect(element.textContent).toContain('Configuración');
    component.logout();
    expect(auth.logout).toHaveBeenCalledOnce();
  });

  it('shows patient registration in the scheduler navigation', () => {
    roles = ['AGENDADOR'];
    fixture.destroy();
    fixture = TestBed.createComponent(Layout);
    fixture.detectChanges();

    const element = fixture.nativeElement as HTMLElement;
    expect(element.textContent).toContain('Registrar Paciente');
    expect(element.querySelector('a[href="/registrar-paciente"]')).not.toBeNull();
  });

  it('hides availability management from doctors', () => {
    roles = ['MEDICO'];
    fixture.destroy();
    fixture = TestBed.createComponent(Layout);
    fixture.detectChanges();

    const element = fixture.nativeElement as HTMLElement;
    expect(element.querySelector('a[href="/disponibilidad"]')).toBeNull();
  });

  it('shows the appointments report to doctors, schedulers, and auditors', () => {
    roles = ['MEDICO'];
    fixture.destroy();
    fixture = TestBed.createComponent(Layout);
    fixture.detectChanges();

    let element = fixture.nativeElement as HTMLElement;
    expect(element.querySelector('a[href="/reporte-citas"]')).not.toBeNull();

    roles = ['AGENDADOR'];
    fixture.destroy();
    fixture = TestBed.createComponent(Layout);
    fixture.detectChanges();
    element = fixture.nativeElement as HTMLElement;
    expect(element.querySelector('a[href="/reporte-citas"]')).not.toBeNull();

    roles = ['AUDITOR'];
    fixture.destroy();
    fixture = TestBed.createComponent(Layout);
    fixture.detectChanges();
    element = fixture.nativeElement as HTMLElement;
    expect(element.querySelector('a[href="/reporte-citas"]')).not.toBeNull();

    roles = ['PACIENTE'];
    fixture.destroy();
    fixture = TestBed.createComponent(Layout);
    fixture.detectChanges();
    element = fixture.nativeElement as HTMLElement;
    expect(element.querySelector('a[href="/reporte-citas"]')).toBeNull();
  });

  it('shows the read-only workspace links to auditors', () => {
    roles = ['AUDITOR'];
    fixture.destroy();
    fixture = TestBed.createComponent(Layout);
    fixture.detectChanges();

    const element = fixture.nativeElement as HTMLElement;
    expect(element.querySelector('a[href="/agenda"]')).not.toBeNull();
    expect(element.querySelector('a[href="/historial-citas"]')).not.toBeNull();
    expect(element.querySelector('a[href="/reporte-citas"]')).not.toBeNull();
    expect(element.querySelector('a[href="/agendar-cita"]')).toBeNull();
    expect(element.querySelector('a[href="/configuracion"]')).toBeNull();
    expect(element.querySelector('a[href="/medicos"]')).toBeNull();
  });

  it('shows staff history to administrators, schedulers, and doctors', () => {
    for (const role of ['ADMIN', 'AGENDADOR', 'MEDICO']) {
      roles = [role];
      fixture.destroy();
      fixture = TestBed.createComponent(Layout);
      fixture.detectChanges();

      const historyLink = (fixture.nativeElement as HTMLElement)
        .querySelector('a[href="/historial-citas"]');
      expect(historyLink).not.toBeNull();
      expect(historyLink?.textContent).toContain('Historial');
    }
  });

  it('keeps patient history in the menu without showing staff history', () => {
    roles = ['PACIENTE'];
    fixture.destroy();
    fixture = TestBed.createComponent(Layout);
    fixture.detectChanges();

    const element = fixture.nativeElement as HTMLElement;
    expect(element.querySelector('a[href="/historial-citas"]')).toBeNull();
    expect(element.querySelector('a[href="/historial"]')?.textContent)
      .toContain('Historial de Citas');
  });
});
