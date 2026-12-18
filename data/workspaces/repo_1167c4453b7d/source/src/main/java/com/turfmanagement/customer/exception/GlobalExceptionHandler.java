package com.turfmanagement.customer.exception;

import java.time.LocalDateTime;
import java.time.ZoneId;
import java.util.LinkedHashMap;
import java.util.Map;

import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.http.converter.HttpMessageNotReadableException;
import org.springframework.validation.FieldError;
import org.springframework.web.bind.MethodArgumentNotValidException;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.RestControllerAdvice;

import com.turfmanagement.customer.dto.ApiErrorResponse;

import jakarta.servlet.http.HttpServletRequest;
import org.springframework.web.method.annotation.MethodArgumentTypeMismatchException;

@RestControllerAdvice
public class GlobalExceptionHandler {
	@ExceptionHandler(HttpMessageNotReadableException.class)
	public ResponseEntity<ApiErrorResponse>
	handleHttpMessageNotReadableException(
			HttpMessageNotReadableException exception,
			HttpServletRequest request) {

		ApiErrorResponse errorResponse =
				ApiErrorResponse.builder()
						.timestamp(
								LocalDateTime.now(ZoneId.of("Asia/Kolkata"))
						)
						.status(
								HttpStatus.BAD_REQUEST.value()
						)
						.error(
								HttpStatus.BAD_REQUEST
										.getReasonPhrase()
						)
						.message(
								"Malformed or unreadable JSON request"
						)
						.path(
								request.getRequestURI()
						)
						.validationErrors(null)
						.build();

		return ResponseEntity
				.status(HttpStatus.BAD_REQUEST)
				.body(errorResponse);
	}

	@ExceptionHandler(MethodArgumentTypeMismatchException.class)
	public ResponseEntity<ApiErrorResponse>
	handleMethodArgumentTypeMismatch(
			MethodArgumentTypeMismatchException exception,
			HttpServletRequest request) {

		String message =
				"Invalid value '"
						+ exception.getValue()
						+ "' for parameter '"
						+ exception.getName()
						+ "'";

		ApiErrorResponse response =
				ApiErrorResponse.builder()
						.timestamp(
								LocalDateTime.now(ZoneId.of("Asia/Kolkata"))
						)
						.status(
								HttpStatus.BAD_REQUEST.value()
						)
						.error(
								HttpStatus.BAD_REQUEST
										.getReasonPhrase()
						)
						.message(
								message
						)
						.path(
								request.getRequestURI()
						)
						.validationErrors(
								null
						)
						.build();

		return ResponseEntity
				.status(HttpStatus.BAD_REQUEST)
				.body(response);
	}


	@ExceptionHandler(DuplicateCustomerException.class)
	public ResponseEntity<ApiErrorResponse> handleDuplicateCustomer(DuplicateCustomerException exception,
			HttpServletRequest request) {
		ApiErrorResponse response = buildErrorResponse(HttpStatus.CONFLICT, exception.getMessage(),
				request.getRequestURI(), null);

		return ResponseEntity.status(HttpStatus.CONFLICT).body(response);
	}

	@ExceptionHandler(CustomerNotFoundException.class)
	public ResponseEntity<ApiErrorResponse> handleCustomerNotFound(CustomerNotFoundException exception,
			HttpServletRequest request) {

		ApiErrorResponse response = buildErrorResponse(HttpStatus.NOT_FOUND, exception.getMessage(),
				request.getRequestURI(), null);

		return ResponseEntity.status(HttpStatus.NOT_FOUND).body(response);
	}

	@ExceptionHandler(InvalidRoleException.class)
	public ResponseEntity<ApiErrorResponse> handleInvalidRole(InvalidRoleException exception,
			HttpServletRequest request) {

		ApiErrorResponse response = buildErrorResponse(HttpStatus.BAD_REQUEST, exception.getMessage(),
				request.getRequestURI(), null);

		return ResponseEntity.status(HttpStatus.BAD_REQUEST).body(response);
	}

	@ExceptionHandler(MethodArgumentNotValidException.class)
	public ResponseEntity<ApiErrorResponse> handleValidationErrors(MethodArgumentNotValidException exception,
			HttpServletRequest request) {

		Map<String, String> validationErrors = new LinkedHashMap<>();

		for (FieldError error : exception.getBindingResult().getFieldErrors()) {
			validationErrors.put(error.getField(), error.getDefaultMessage());
		}

		ApiErrorResponse response = buildErrorResponse(HttpStatus.BAD_REQUEST, "Request validation failed",
				request.getRequestURI(), validationErrors);

		return ResponseEntity.status(HttpStatus.BAD_REQUEST).body(response);
	}

	@ExceptionHandler(Exception.class)
	public ResponseEntity<ApiErrorResponse> handleUnexpectedException(Exception exception, HttpServletRequest request) {
		ApiErrorResponse response = buildErrorResponse(HttpStatus.INTERNAL_SERVER_ERROR, "An Unexpected error occured",
				request.getRequestURI(), null);

		return ResponseEntity.status(HttpStatus.INTERNAL_SERVER_ERROR).body(response);
	}

	private ApiErrorResponse buildErrorResponse(HttpStatus status, String message, String path,
			Map<String, String> validationErrors) {

		return ApiErrorResponse.builder().timestamp(LocalDateTime.now(ZoneId.of("Asia/Kolkata"))).status(status.value())
				.error(status.getReasonPhrase()).message(message).path(path).validationErrors(validationErrors).build();

	}

	@ExceptionHandler(InvalidCredentialsException.class)
	public ResponseEntity<ApiErrorResponse> handleInvalidCredentials(InvalidCredentialsException exception, HttpServletRequest request){
		
		ApiErrorResponse response = buildErrorResponse(
				HttpStatus.UNAUTHORIZED,
				exception.getMessage(),
				request.getRequestURI(),
				null
				);
		
		return ResponseEntity.status(HttpStatus.UNAUTHORIZED).body(response);
	}
}
