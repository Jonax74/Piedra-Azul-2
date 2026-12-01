import { ComponentFixture, TestBed } from '@angular/core/testing';
import { of } from 'rxjs';
import { Configuracion } from './configuracion';
import { ConfiguracionService } from '../../core/services/configuracion.service';

describe('Configuracion', () => {
  let component: Configuracion;
  let fixture: ComponentFixture<Configuracion>;
  let configuracionService: {
    getConfiguracion: ReturnType<typeof vi.fn>;
    actualizarConfiguracion: ReturnType<typeof vi.fn>;
  };

  beforeEach(async () => {
    const savedConfiguration = {
      semanas_agendamiento: 6,
      horas_cancelacion: 72,
      activo: true,
    };
    configuracionService = {
      getConfiguracion: vi.fn().mockReturnValue(of(savedConfiguration)),
      actualizarConfiguracion: vi.fn().mockReturnValue(of(savedConfiguration)),
    };
    await TestBed.configureTestingModule({
      imports: [Configuracion],
      providers: [{ provide: ConfiguracionService, useValue: configuracionService }],
    }).compileComponents();

    fixture = TestBed.createComponent(Configuracion);
    component = fixture.componentInstance;
    fixture.detectChanges();
    await fixture.whenStable();
  });

  it('loads the persisted configuration', () => {
    expect(configuracionService.getConfiguracion).toHaveBeenCalledOnce();
    expect(component.bookingWeeks).toBe(6);
    expect(component.lastSavedWeeks).toBe(6);
    expect(component.cancellationHours).toBe(72);
    expect(component.lastSavedCancellationHours).toBe(72);
    expect(component.isLoading).toBe(false);
  });

  it('rejects values outside the supported week range without saving', () => {
    component.bookingWeeks = 53;

    component.guardar();

    expect(component.fieldError).toBe('Usa un número entero entre 1 y 52.');
    expect(configuracionService.actualizarConfiguracion).not.toHaveBeenCalled();
  });

  it('saves the selected value and updates the reset value', () => {
    component.bookingWeeks = 12;
    component.cancellationHours = 24;
    component.autonomousBooking = false;

    component.guardar();

    expect(configuracionService.actualizarConfiguracion).toHaveBeenCalledWith({
      semanas_agendamiento: 12,
      horas_cancelacion: 24,
      activo: false,
    });
    expect(component.lastSavedWeeks).toBe(12);
    expect(component.lastSavedCancellationHours).toBe(24);
    expect(component.feedback).toBe('Configuración guardada correctamente.');
    expect(component.isSaving).toBe(false);
  });

  it('rejects cancellation hours outside the supported range without saving', () => {
    component.cancellationHours = 721;

    component.guardar();

    expect(component.cancellationHoursError).toBe('Usa un número entero entre 1 y 720.');
    expect(configuracionService.actualizarConfiguracion).not.toHaveBeenCalled();
  });

  it('restores both persisted settings', () => {
    component.bookingWeeks = 12;
    component.cancellationHours = 24;

    fixture.nativeElement.querySelector('.secondary-button').click();
    fixture.detectChanges();

    expect(component.bookingWeeks).toBe(6);
    expect(component.cancellationHours).toBe(72);
  });
});
