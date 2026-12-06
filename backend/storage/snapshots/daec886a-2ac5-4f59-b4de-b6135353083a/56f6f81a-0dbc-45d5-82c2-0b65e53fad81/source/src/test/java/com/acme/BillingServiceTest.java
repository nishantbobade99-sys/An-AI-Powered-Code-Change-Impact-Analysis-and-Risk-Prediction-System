package com.acme;
import com.acme.service.BillingService;
import org.junit.jupiter.api.Test;
public class BillingServiceTest { @Test void testCharge() { new BillingService().charge(5.0); } }
