from django.db import models
from django.contrib.auth.models import User
from django.core.validators import MinValueValidator
from decimal import Decimal


class Listing(models.Model):
    """Model representing a property listing."""
    title = models.CharField(max_length=200)
    description = models.TextField()
    location = models.CharField(max_length=100)
    price_per_night = models.DecimalField(
        max_digits=10, 
        decimal_places=2,
        validators=[MinValueValidator(Decimal('0.01'))]
    )
    availability = models.BooleanField(default=True)
    host = models.ForeignKey(User, on_delete=models.CASCADE, related_name='listings')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['location']),
            models.Index(fields=['price_per_night']),
            models.Index(fields=['availability']),
            models.Index(fields=['created_at']),
        ]

    def __str__(self):
        return f"{self.title} - {self.location}"

    @property
    def is_available(self):
        """Check if listing is currently available."""
        return self.availability

    def get_bookings_count(self):
        """Get total number of bookings for this listing."""
        return self.bookings.count()

    def get_confirmed_bookings_count(self):
        """Get number of confirmed bookings for this listing."""
        return self.bookings.filter(status='confirmed').count()


class Booking(models.Model):
    """Model representing a booking."""
    
    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('confirmed', 'Confirmed'),
        ('canceled', 'Canceled'),
    ]
    
    listing = models.ForeignKey(Listing, on_delete=models.CASCADE, related_name='bookings')
    guest = models.ForeignKey(User, on_delete=models.CASCADE, related_name='bookings')
    start_date = models.DateField()
    end_date = models.DateField()
    total_price = models.DecimalField(
        max_digits=10, 
        decimal_places=2,
        validators=[MinValueValidator(Decimal('0.01'))]
    )
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['start_date', 'end_date']),
            models.Index(fields=['status']),
            models.Index(fields=['created_at']),
        ]
        constraints = [
            models.CheckConstraint(
                check=models.Q(end_date__gt=models.F('start_date')),
                name='end_date_after_start_date'
            ),
        ]

    def __str__(self):
        return f"Booking {self.id} - {self.listing.title} ({self.start_date} to {self.end_date})"

    @property
    def nights(self):
        """Calculate number of nights for the booking."""
        return (self.end_date - self.start_date).days

    def calculate_total_price(self):
        """Calculate and save the total price based on nights and listing price."""
        self.total_price = self.nights * self.listing.price_per_night
        self.save(update_fields=['total_price'])

    def save(self, *args, **kwargs):
        """Override save to calculate total price."""
        if not self.total_price:
            # Calculate total price if not set
            nights = (self.end_date - self.start_date).days
            self.total_price = nights * self.listing.price_per_night
        super().save(*args, **kwargs)

    @property
    def is_active(self):
        """Check if booking is active (confirmed and not past end date)."""
        from django.utils import timezone
        return self.status == 'confirmed' and self.end_date >= timezone.now().date()

    @property
    def can_be_canceled(self):
        """Check if booking can be canceled."""
        from django.utils import timezone
        return self.status in ['pending', 'confirmed'] and self.start_date > timezone.now().date()