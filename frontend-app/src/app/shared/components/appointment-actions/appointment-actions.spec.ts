import { ComponentFixture, TestBed } from '@angular/core/testing';
import { of, throwError } from 'rxjs';
import { Auth } from '../../../core/services/auth';
import { CitasService } from '../../../core/services/citas.service';
import { ConfiguracionService } from '../../../core/services/configuracion.service';
import { Cita } from '../../models/cita.model';
import { AppointmentActions } from './appointment-actions';

describe('AppointmentActions', () => {
  let fixture: ComponentFixture<AppointmentActions>;
  const updatedAppointment: Cita = {
    id: 12,
    paciente: 5,
    medico: 3,
    fecha_hora: '2099-01-05T10:00:00-05:00',
    estado: 'CONFIRMADA',
  };
  const actualizarEstadoCita = vi.fn(() => of(updatedAppointment));
  const authRoles = vi.fn(() => ['PACIENTE']);
  const getConfiguracion = vi.fn(() => of({
    semanas_agendamiento: 4,
    horas_cancelacion: 48,
    activo: true,
  }));
  const getFechasDisponibles = vi.fn(() => of({
    medico: 3,
    mes: '2099-01',
    fechas: ['2099-01-05'],
  }));
  const getFranjasDisponibles = vi.fn(() => of({
    medico: 3,
    fecha: '2099-01-05',
    cantidad: 1,
    franjas: [{
      fecha: '2099-01-05',
      hora: '11:00',
      fecha_hora: '2099-01-05T11:00:00-05:00',
    }],
  }));

  beforeEach(async () => {
    getFechasDisponibles.mockClear();
    getFranjasDisponibles.mockClear();
    actualizarEstadoCita.mockClear();
    getConfiguracion.mockReset();
    getConfiguracion.mockReturnValue(of({
      semanas_agendamiento: 4,
      horas_cancelacion: 48,
      activo: true,
    }));
    authRoles.mockReturnValue(['PACIENTE']);
    await TestBed.configureTestingModule({
      imports: [AppointmentActions],
      providers: [
        {
          provide: CitasService,
          useValue: {
            actualizarEstadoCita,
            getFranjasDisponibles,
            getFechasDisponibles,
          },
        },
        {
          provide: ConfiguracionService,
          useValue: {
            getConfiguracion,
          },
        },
        {
          provide: Auth,
          useValue: { roles: authRoles },
        },
      ],
    }).compileComponents();

    fixture = TestBed.createComponent(AppointmentActions);
    fixture.componentRef.setInput('cita', {
      id: 12,
      paciente: 5,
      medico: 3,
      fecha_hora: '2099-01-05T10:00:00-05:00',
      estado: 'PROGRAMADA',
    } satisfies Cita);
    fixture.detectChanges();
  });

  it('renders icon-only buttons with accessible labels', () => {
    const buttons = fixture.nativeElement.querySelectorAll('.icon-action');
    expect(buttons).toHaveLength(3);
    expect(
      Array.from(buttons as NodeListOf<HTMLButtonElement>).map((button) =>
        button.getAttribute('aria-label'),
      ),
    ).toEqual(['Confirmar cita', 'Reagendar cita', 'Cancelar cita']);
  });

  it('does not expose appointment actions to auditors', () => {
    authRoles.mockReturnValue(['AUDITOR']);
    fixture.destroy();
    fixture = TestBed.createComponent(AppointmentActions);
    fixture.componentRef.setInput('cita', {
      id: 12,
      paciente: 5,
      medico: 3,
      fecha_hora: '2099-01-05T10:00:00-05:00',
      estado: 'PROGRAMADA',
    } satisfies Cita);
    fixture.detectChanges();

    expect(fixture.componentInstance.canEdit).toBe(false);
    expect(fixture.nativeElement.querySelectorAll('.icon-action')).toHaveLength(0);
    expect(fixture.nativeElement.querySelector('.staff-action-menu')).toBeNull();
  });

  it('confirms an appointment and emits the updated record', () => {
    const onUpdated = vi.fn();
    fixture.componentInstance.citaActualizada.subscribe(onUpdated);

    const confirmButton = fixture.nativeElement.querySelector(
      '[aria-label="Confirmar cita"]',
    ) as HTMLButtonElement;
    confirmButton.click();
    fixture.detectChanges();
    const submitButton = fixture.nativeElement.querySelector(
      '.dialog-actions .primary-button',
    ) as HTMLButtonElement;
    submitButton.click();
    fixture.detectChanges();

    expect(actualizarEstadoCita).toHaveBeenCalledWith(12, {
      estado: 'CONFIRMADA',
    });

    expect(onUpdated).toHaveBeenCalledWith(updatedAppointment);
  });

  it('explains why a patient cannot cancel within the configured hours', () => {
    getConfiguracion.mockReturnValue(of({
      semanas_agendamiento: 4,
      horas_cancelacion: 72,
      activo: true,
    }));
    fixture.componentRef.setInput('cita', {
      id: 12,
      paciente: 5,
      medico: 3,
      fecha_hora: new Date(Date.now() + 71 * 60 * 60 * 1000).toISOString(),
      estado: 'PROGRAMADA',
    } satisfies Cita);
    fixture.componentInstance.openStatusConfirmation('CANCELADA');
    fixture.detectChanges();

    expect(fixture.nativeElement.querySelector('#status-title').textContent)
      .toContain('No puedes cancelar esta cita');
    expect(fixture.nativeElement.textContent).toContain('72 horas');
    expect(fixture.nativeElement.querySelector('.danger-button')).toBeNull();
    expect(fixture.nativeElement.querySelector('.dialog-actions').textContent)
      .toContain('Entendido');
    expect(actualizarEstadoCita).not.toHaveBeenCalled();
  });

  it('keeps staff cancellation available without requiring a reason', () => {
    authRoles.mockReturnValue(['AGENDADOR']);
    fixture.componentRef.setInput('cita', {
      id: 12,
      paciente: 5,
      medico: 3,
      fecha_hora: new Date(Date.now() + 47 * 60 * 60 * 1000).toISOString(),
      estado: 'PROGRAMADA',
    } satisfies Cita);
    fixture.componentInstance.openStatusConfirmation('CANCELADA');
    fixture.detectChanges();

    expect(fixture.nativeElement.querySelector('#status-title').textContent)
      .toContain('Cancelar cita');
    expect(fixture.nativeElement.querySelector('.danger-button')).not.toBeNull();
    expect(fixture.nativeElement.querySelector('#cancellation-reason-type')).not.toBeNull();
    expect(fixture.nativeElement.querySelector('#cancellation-reason')).toBeNull();
    expect((fixture.nativeElement.querySelector('.danger-button') as HTMLButtonElement).disabled)
      .toBe(false);

    (fixture.nativeElement.querySelector('.danger-button') as HTMLButtonElement).click();
    fixture.detectChanges();
    expect(actualizarEstadoCita).toHaveBeenCalledWith(12, {
      estado: 'CANCELADA',
    });
  });

  it('requires a reason type and submits a trimmed detail for Other', () => {
    const onUpdated = vi.fn();
    fixture.componentInstance.citaActualizada.subscribe(onUpdated);
    const cancelButton = fixture.nativeElement.querySelector(
      '[aria-label="Cancelar cita"]',
    ) as HTMLButtonElement;
    cancelButton.click();
    fixture.detectChanges();

    expect(fixture.componentInstance.requiresCancellationType).toBe(true);
    const reasonTypeInput = fixture.nativeElement.querySelector(
      '#cancellation-reason-type',
    ) as HTMLSelectElement;
    const submitButton = fixture.nativeElement.querySelector(
      '.dialog-actions .primary-button',
    ) as HTMLButtonElement;

    expect(reasonTypeInput).not.toBeNull();
    expect(submitButton.disabled).toBe(true);

    reasonTypeInput.value = 'OTRO';
    reasonTypeInput.dispatchEvent(new Event('change'));
    fixture.detectChanges();
    expect(fixture.componentInstance.requiresCancellationReason).toBe(true);

    const reasonInput = fixture.nativeElement.querySelector(
      '#cancellation-reason',
    ) as HTMLTextAreaElement;
    expect(reasonInput).not.toBeNull();
    expect(submitButton.disabled).toBe(true);

    reasonInput.value = '  No puedo asistir.  ';
    reasonInput.dispatchEvent(new Event('input'));
    fixture.detectChanges();
    expect(submitButton.disabled).toBe(false);

    submitButton.click();
    fixture.detectChanges();

    expect(actualizarEstadoCita).toHaveBeenCalledWith(12, {
      estado: 'CANCELADA',
      tipo_motivo_cancelacion: 'OTRO',
      motivo_cancelacion: 'No puedo asistir.',
    });
    expect(onUpdated).toHaveBeenCalledWith(updatedAppointment);
  });

  it('submits a predefined cancellation reason without extra text', () => {
    fixture.componentInstance.openStatusConfirmation('CANCELADA');
    fixture.detectChanges();
    const reasonTypeInput = fixture.nativeElement.querySelector(
      '#cancellation-reason-type',
    ) as HTMLSelectElement;

    reasonTypeInput.value = 'SALUD';
    reasonTypeInput.dispatchEvent(new Event('change'));
    fixture.detectChanges();

    expect(fixture.nativeElement.querySelector('#cancellation-reason')).toBeNull();
    const submitButton = fixture.nativeElement.querySelector(
      '.dialog-actions .primary-button',
    ) as HTMLButtonElement;
    expect(submitButton.disabled).toBe(false);
    submitButton.click();
    fixture.detectChanges();

    expect(actualizarEstadoCita).toHaveBeenCalledWith(12, {
      estado: 'CANCELADA',
      tipo_motivo_cancelacion: 'SALUD',
    });
  });

  it('does not allow patient cancellation when the policy cannot be loaded', () => {
    getConfiguracion.mockReturnValue(throwError(() => new Error('offline')));
    fixture.componentInstance.openStatusConfirmation('CANCELADA');
    fixture.detectChanges();

    expect(fixture.nativeElement.textContent)
      .toContain('No fue posible consultar el plazo de cancelación vigente.');
    expect((fixture.nativeElement.querySelector(
      '.dialog-actions .primary-button',
    ) as HTMLButtonElement).disabled).toBe(true);
    expect(actualizarEstadoCita).not.toHaveBeenCalled();
  });

  it('loads the availability calendar and fetches slots when a date is selected', () => {
    fixture.componentInstance.openReschedule();
    expect(getFechasDisponibles).toHaveBeenCalledOnce();

    fixture.componentInstance.availableDates = new Set(['2099-01-05']);
    fixture.componentInstance.selectDate('2099-01-05');

    expect(getFranjasDisponibles).toHaveBeenCalledWith(3, '2099-01-05');
    expect(fixture.componentInstance.slots).toEqual([
      {
        fecha: '2099-01-05',
        hora: '11:00',
        fecha_hora: '2099-01-05T11:00:00-05:00',
      },
    ]);
  });

  it('offers the valid staff actions for each active appointment state', () => {
    authRoles.mockReturnValue(['AGENDADOR']);
    const cases: Array<{ estado: Cita['estado']; acciones: string[] }> = [
      {
        estado: 'PROGRAMADA',
        acciones: ['Confirmar', 'Reagendar', 'Atendida', 'No asistida', 'Cancelar'],
      },
      {
        estado: 'CONFIRMADA',
        acciones: ['Reagendar', 'Atendida', 'No asistida', 'Cancelar'],
      },
      {
        estado: 'REAGENDADA',
        acciones: ['Confirmar', 'Reagendar', 'Atendida', 'No asistida', 'Cancelar'],
      },
    ];

    for (const { estado, acciones } of cases) {
      fixture.componentRef.setInput('cita', {
        id: 12,
        paciente: 5,
        medico: 3,
        fecha_hora: '2099-01-05T10:00:00-05:00',
        estado,
      } satisfies Cita);
      fixture.detectChanges();

      const trigger = fixture.nativeElement.querySelector(
        '.staff-menu-trigger',
      ) as HTMLButtonElement;
      trigger.click();
      fixture.detectChanges();

      const renderedActions = Array.from(
        fixture.nativeElement.querySelectorAll('[role="menuitem"]') as NodeListOf<HTMLButtonElement>,
      ).map((button) => button.textContent.trim());
      expect(renderedActions).toEqual(acciones);

      trigger.click();
      fixture.detectChanges();
    }
  });

  it('does not render a staff menu for final appointment states', () => {
    authRoles.mockReturnValue(['AGENDADOR']);

    for (const estado of ['ATENDIDA', 'NO_ASISTIDA', 'CANCELADA'] as const) {
      fixture.componentRef.setInput('cita', {
        id: 12,
        paciente: 5,
        medico: 3,
        fecha_hora: '2099-01-05T10:00:00-05:00',
        estado,
      } satisfies Cita);
      fixture.detectChanges();

      expect(fixture.nativeElement.querySelector('.staff-menu-trigger')).toBeNull();
      expect(fixture.nativeElement.querySelector('[role="menu"]')).toBeNull();
    }
  });

  it('keeps the patient icon actions and does not render the staff menu', () => {
    authRoles.mockReturnValue(['PACIENTE']);
    fixture.componentRef.setInput('cita', {
      id: 12,
      paciente: 5,
      medico: 3,
      fecha_hora: '2099-01-05T10:00:00-05:00',
      estado: 'PROGRAMADA',
    } satisfies Cita);
    fixture.detectChanges();

    const buttons = fixture.nativeElement.querySelectorAll('.icon-action');
    expect(
      Array.from(buttons as NodeListOf<HTMLButtonElement>).map((button) =>
        button.getAttribute('aria-label'),
      ),
    ).toEqual(['Confirmar cita', 'Reagendar cita', 'Cancelar cita']);
    expect(fixture.nativeElement.querySelector('.staff-menu-trigger')).toBeNull();
  });

  it('only updates attended or no-show status after staff confirms the dialog', () => {
    authRoles.mockReturnValue(['AGENDADOR']);

    for (const [estado, actionLabel, title] of [
      ['ATENDIDA', 'Atendida', 'Marcar cita como atendida'],
      ['NO_ASISTIDA', 'No asistida', 'Marcar cita como no asistida'],
    ] as const) {
      fixture.componentRef.setInput('cita', {
        id: 12,
        paciente: 5,
        medico: 3,
        fecha_hora: '2099-01-05T10:00:00-05:00',
        estado: 'PROGRAMADA',
      } satisfies Cita);
      fixture.detectChanges();

      const trigger = fixture.nativeElement.querySelector(
        '.staff-menu-trigger',
      ) as HTMLButtonElement;
      trigger.click();
      fixture.detectChanges();
      const action = Array.from(
        fixture.nativeElement.querySelectorAll('[role="menuitem"]') as NodeListOf<HTMLButtonElement>,
      ).find((button) => button.textContent.trim() === actionLabel);
      expect(action).toBeDefined();
      action?.click();
      fixture.detectChanges();

      expect(fixture.nativeElement.querySelector('#status-title').textContent.trim())
        .toBe(title);
      expect(actualizarEstadoCita).not.toHaveBeenCalled();

      const backButton = fixture.nativeElement.querySelector(
        '.dialog-actions .secondary-button',
      ) as HTMLButtonElement;
      backButton.click();
      fixture.detectChanges();
      expect(actualizarEstadoCita).not.toHaveBeenCalled();

      trigger.click();
      fixture.detectChanges();
      const confirmAction = Array.from(
        fixture.nativeElement.querySelectorAll('[role="menuitem"]') as NodeListOf<HTMLButtonElement>,
      ).find((button) => button.textContent.trim() === actionLabel);
      confirmAction?.click();
      fixture.detectChanges();
      expect(actualizarEstadoCita).not.toHaveBeenCalled();

      const continueButton = Array.from(
        fixture.nativeElement.querySelectorAll('.dialog-actions .primary-button') as NodeListOf<HTMLButtonElement>,
      ).find((button) => button.textContent.trim() === 'Sí, continuar');
      expect(continueButton).toBeDefined();
      continueButton?.click();
      fixture.detectChanges();
      expect(actualizarEstadoCita).toHaveBeenCalledOnce();
      expect(actualizarEstadoCita).toHaveBeenCalledWith(12, { estado });
      actualizarEstadoCita.mockClear();
    }
  });
});
