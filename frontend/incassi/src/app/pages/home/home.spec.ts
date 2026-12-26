import {provideHttpClient} from '@angular/common/http';
import {HttpTestingController, provideHttpClientTesting} from '@angular/common/http/testing';
import {type ComponentFixture, TestBed} from '@angular/core/testing';
import {provideRouter, Router} from '@angular/router';
import {DocumentService} from '../../services/document-service';
import {Home} from './home';

describe('Home', () => {
  let fixture: ComponentFixture<Home>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [Home],
      providers: [provideHttpClient(), provideHttpClientTesting(), provideRouter([])],
    }).compileComponents();

    fixture = TestBed.createComponent(Home);
    fixture.detectChanges();
  });

  it('opens the new-incasso page to create an incasso', () => {
    const navigate = vi.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);

    fixture.componentInstance.onCreateIncasso();

    expect(navigate).toHaveBeenCalledWith(['/incassi/new']);
  });

  it('no longer builds an incasso form in a drawer', () => {
    expect(fixture.nativeElement.querySelector('app-incasso-form')).toBeNull();
  });

  it('takes the documents off the carousel once their incasso is deleted', async () => {
    const LIST_URL = 'http://localhost:8000/api/v1/incassi/documents?limit=10';
    const httpMock = TestBed.inject(HttpTestingController);
    const busta = {id: 7, incasso_id: 3, type_of_media: 'busta', creation_date: '2026-09-29T10:15:00'};
    httpMock.expectOne(LIST_URL).flush([{...busta, payments_count: 1, total: 80}]);
    // Not `whenStable`: the preview of the card stays pending.
    await vi.waitFor(() => {
      fixture.detectChanges();
      expect(fixture.nativeElement.querySelector('app-document-actions')).not.toBeNull();
    });

    const deleted = TestBed.inject(DocumentService).deleteIncasso(3);
    httpMock.expectOne('http://localhost:8000/api/v1/incassi/3').flush(null, {status: 204, statusText: 'No Content'});
    await deleted;
    fixture.detectChanges();

    expect(fixture.nativeElement.querySelector('app-document-actions')).toBeNull();
    httpMock.expectOne(LIST_URL);
  });
});
