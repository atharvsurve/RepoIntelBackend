package com.turfmanagement.customer.config;

import java.util.Collection;
import java.util.List;

import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.core.convert.converter.Converter;
import org.springframework.http.HttpMethod;
import org.springframework.security.authentication.AbstractAuthenticationToken;
import org.springframework.security.config.Customizer;
import org.springframework.security.config.annotation.web.builders.HttpSecurity;
import org.springframework.security.config.http.SessionCreationPolicy;
import org.springframework.security.core.GrantedAuthority;
import org.springframework.security.core.authority.SimpleGrantedAuthority;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.security.oauth2.server.resource.authentication.JwtAuthenticationToken;
import org.springframework.security.web.SecurityFilterChain;

@Configuration
public class SecurityConfig {

	@Bean
	public SecurityFilterChain securityFilterChain(HttpSecurity http) throws Exception{
		http.csrf( csrf -> csrf.disable())
		.sessionManagement( session ->
		session.sessionCreationPolicy(
				SessionCreationPolicy.STATELESS
				) )
		.authorizeHttpRequests( authorize -> authorize
				.requestMatchers(
						HttpMethod.POST,
						"/api/customers/register",
						"/api/customers/login"
						).permitAll()

				.requestMatchers("/swagger-ui/**",
						"/swagger-ui.html",
						"/v3/api-docs/**",
						"/actuator/health",
						"/error").permitAll()
				.anyRequest().authenticated()
				).oauth2ResourceServer( oauth2 -> oauth2.jwt(
						jwt -> jwt.jwtAuthenticationConverter(jwtAuthenticationConverter())
						))
//		.httpBasic(Customizer
//		.withDefaults())
		;

		return http.build();


	}

	@Bean
	public Converter<Jwt, AbstractAuthenticationToken> jwtAuthenticationConverter(){
		return jwt -> {
			List<String> roleClaims = jwt.getClaimAsStringList("roles");
			Collection<GrantedAuthority> authorities = roleClaims == null ? List.of() :
				roleClaims.stream().map(SimpleGrantedAuthority::new).map(authority ->
				(GrantedAuthority) authority).toList();

			return new JwtAuthenticationToken(jwt, authorities, jwt.getSubject());
		};
	}

}
