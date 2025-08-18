from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated, IsAuthenticatedOrReadOnly
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework.filters import SearchFilter, OrderingFilter
from drf_yasg.utils import swagger_auto_schema
from drf_yasg import openapi
from django.db.models import Q
from .models import Listing, Booking
from .serializers import ListingSerializer, BookingSerializer


class ListingViewSet(viewsets.ModelViewSet):
    """
    ViewSet for managing listings.
    Provides CRUD operations for property listings.
    """
    queryset = Listing.objects.all()
    serializer_class = ListingSerializer
    permission_classes = [IsAuthenticatedOrReadOnly]
    filter_backends = [DjangoFilterBackend, SearchFilter, OrderingFilter]
    filterset_fields = ['location', 'price_per_night', 'availability']
    search_fields = ['title', 'description', 'location']
    ordering_fields = ['created_at', 'price_per_night', 'title']
    ordering = ['-created_at']

    def get_permissions(self):
        """
        Instantiate and return the list of permissions required for this view.
        """
        if self.action in ['create', 'update', 'partial_update', 'destroy']:
            permission_classes = [IsAuthenticated]
        else:
            permission_classes = [IsAuthenticatedOrReadOnly]
        return [permission() for permission in permission_classes]

    def perform_create(self, serializer):
        """
        Save the listing with the current user as the host.
        """
        serializer.save(host=self.request.user)

    @swagger_auto_schema(
        method='get',
        operation_description="Get available listings based on date range",
        manual_parameters=[
            openapi.Parameter(
                'start_date',
                openapi.IN_QUERY,
                description="Start date (YYYY-MM-DD)",
                type=openapi.TYPE_STRING,
                format=openapi.FORMAT_DATE
            ),
            openapi.Parameter(
                'end_date',
                openapi.IN_QUERY,
                description="End date (YYYY-MM-DD)",
                type=openapi.TYPE_STRING,
                format=openapi.FORMAT_DATE
            ),
        ],
        responses={200: ListingSerializer(many=True)}
    )
    @action(detail=False, methods=['get'])
    def available(self, request):
        """
        Get listings available for booking within a date range.
        """
        start_date = request.query_params.get('start_date')
        end_date = request.query_params.get('end_date')
        
        queryset = self.get_queryset().filter(availability=True)
        
        if start_date and end_date:
            # Filter out listings that have conflicting bookings
            conflicting_bookings = Booking.objects.filter(
                Q(start_date__lte=end_date) & Q(end_date__gte=start_date),
                status__in=['confirmed', 'pending']
            ).values_list('listing_id', flat=True)
            
            queryset = queryset.exclude(id__in=conflicting_bookings)
        
        serializer = self.get_serializer(queryset, many=True)
        return Response(serializer.data)

    @swagger_auto_schema(
        method='get',
        operation_description="Get listings owned by the current user",
        responses={200: ListingSerializer(many=True)}
    )
    @action(detail=False, methods=['get'], permission_classes=[IsAuthenticated])
    def my_listings(self, request):
        """
        Get all listings owned by the authenticated user.
        """
        queryset = self.get_queryset().filter(host=request.user)
        serializer = self.get_serializer(queryset, many=True)
        return Response(serializer.data)


class BookingViewSet(viewsets.ModelViewSet):
    """
    ViewSet for managing bookings.
    Provides CRUD operations for property bookings.
    """
    queryset = Booking.objects.all()
    serializer_class = BookingSerializer
    permission_classes = [IsAuthenticated]
    filter_backends = [DjangoFilterBackend, OrderingFilter]
    filterset_fields = ['status', 'listing']
    ordering_fields = ['created_at', 'start_date', 'end_date']
    ordering = ['-created_at']

    def get_queryset(self):
        """
        Return bookings for the authenticated user.
        Users can only see their own bookings or bookings for their listings.
        """
        user = self.request.user
        if user.is_staff:
            return Booking.objects.all()
        
        # Return bookings where user is either the guest or the host of the listing
        return Booking.objects.filter(
            Q(guest=user) | Q(listing__host=user)
        ).distinct()

    def perform_create(self, serializer):
        """
        Save the booking with the current user as the guest.
        """
        serializer.save(guest=self.request.user)

    @swagger_auto_schema(
        method='get',
        operation_description="Get bookings made by the current user",
        responses={200: BookingSerializer(many=True)}
    )
    @action(detail=False, methods=['get'])
    def my_bookings(self, request):
        """
        Get all bookings made by the authenticated user as a guest.
        """
        queryset = self.get_queryset().filter(guest=request.user)
        serializer = self.get_serializer(queryset, many=True)
        return Response(serializer.data)

    @swagger_auto_schema(
        method='get',
        operation_description="Get bookings for listings owned by the current user",
        responses={200: BookingSerializer(many=True)}
    )
    @action(detail=False, methods=['get'])
    def host_bookings(self, request):
        """
        Get all bookings for listings owned by the authenticated user.
        """
        queryset = self.get_queryset().filter(listing__host=request.user)
        serializer = self.get_serializer(queryset, many=True)
        return Response(serializer.data)

    @swagger_auto_schema(
        method='patch',
        operation_description="Update booking status",
        request_body=openapi.Schema(
            type=openapi.TYPE_OBJECT,
            properties={
                'status': openapi.Schema(
                    type=openapi.TYPE_STRING,
                    enum=['pending', 'confirmed', 'canceled'],
                    description="New booking status"
                )
            },
            required=['status']
        ),
        responses={
            200: BookingSerializer(),
            400: "Bad Request",
            403: "Forbidden",
            404: "Not Found"
        }
    )
    @action(detail=True, methods=['patch'])
    def update_status(self, request, pk=None):
        """
        Update the status of a booking.
        Only the host can confirm/cancel bookings, guests can only cancel their own bookings.
        """
        booking = self.get_object()
        new_status = request.data.get('status')
        
        if not new_status:
            return Response(
                {'error': 'Status is required'}, 
                status=status.HTTP_400_BAD_REQUEST
            )
        
        # Check permissions
        if new_status == 'confirmed' and request.user != booking.listing.host:
            return Response(
                {'error': 'Only the host can confirm bookings'}, 
                status=status.HTTP_403_FORBIDDEN
            )
        
        if new_status == 'canceled':
            if request.user not in [booking.guest, booking.listing.host]:
                return Response(
                    {'error': 'Only the guest or host can cancel bookings'}, 
                    status=status.HTTP_403_FORBIDDEN
                )
        
        booking.status = new_status
        booking.save()
        
        serializer = self.get_serializer(booking)
        return Response(serializer.data)