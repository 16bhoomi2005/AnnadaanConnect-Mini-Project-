function sendFoodNotification(mealDetails) {
  // This will be replaced with actual backend call later
  console.log("Sending to NGOs:", {
    restaurant: "Your Restaurant Name",
    meals: mealDetails.quantity,
    time: mealDetails.pickupTime,
    location: mealDetails.address
  });
  
  alert("NGOs nearby have been notified!");
}

// Example usage when a restaurant has food to donate:
sendFoodNotification({
  quantity: 40,
  pickupTime: "Today 6 PM",
  address: "123 Main Street"
});