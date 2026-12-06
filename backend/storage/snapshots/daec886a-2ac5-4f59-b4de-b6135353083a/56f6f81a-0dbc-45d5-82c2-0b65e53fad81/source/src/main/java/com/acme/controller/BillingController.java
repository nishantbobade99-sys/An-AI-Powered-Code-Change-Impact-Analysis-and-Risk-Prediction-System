package com.acme.controller;
import com.acme.service.BillingService;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RestController;
@RestController
public class BillingController {
  private BillingService billingService;
  @PostMapping("/charge")
  public boolean chargeEndpoint() { return billingService.charge(10.0); }
}
